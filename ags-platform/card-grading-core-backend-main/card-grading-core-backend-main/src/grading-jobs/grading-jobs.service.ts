import {
  BadRequestException,
  ConflictException,
  Inject,
  Injectable,
  NotFoundException,
  Optional,
} from '@nestjs/common';
import { CardStatus, GradingJobStatus, OrderStatus, Prisma } from '@prisma/client';
import { getQueueToken } from '@nestjs/bullmq';
import type { Queue } from 'bullmq';
import { ConfigService } from '@nestjs/config';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import { assertOrderOwnedByActor } from '../common/access/resource-scope';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { PythonGradingService } from '../integrations/python-grading/python-grading.service';
import { PrismaService } from '../prisma/prisma.service';
import { StorageService } from '../storage/storage.service';
import { CreateGradingJobDto } from './dto/create-grading-job.dto';
import { CompleteGradingWebhookDto, GradingScoresDto } from './dto/grading-scores.dto';
import { UpdateGradingJobStatusDto } from './dto/update-grading-job-status.dto';
import { GRADING_DISPATCH_QUEUE } from './grading-jobs.constants';

const ACTIVE_JOB: GradingJobStatus[] = [GradingJobStatus.QUEUED, GradingJobStatus.PROCESSING];

const ALLOWED_TRANSITIONS: Record<GradingJobStatus, GradingJobStatus[]> = {
  [GradingJobStatus.QUEUED]: [GradingJobStatus.PROCESSING, GradingJobStatus.FAILED],
  [GradingJobStatus.PROCESSING]: [GradingJobStatus.COMPLETED, GradingJobStatus.FAILED],
  [GradingJobStatus.COMPLETED]: [],
  [GradingJobStatus.FAILED]: [],
};

@Injectable()
export class GradingJobsService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly pythonGrading: PythonGradingService,
    private readonly audit: AuditLogsService,
    private readonly config: ConfigService,
    private readonly storage: StorageService,
    @Optional()
    @Inject(getQueueToken(GRADING_DISPATCH_QUEUE))
    private readonly gradingQueue: Queue | undefined,
  ) {}

  async create(dto: CreateGradingJobDto, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id: dto.cardId, deletedAt: null },
      include: { order: true },
    });
    if (!card) throw new NotFoundException('Card not found');

    await assertOrderOwnedByActor(this.prisma, card.order, actor);

    if (!(card.rawImageUrl || card.rawImageKey)) {
      throw new BadRequestException('Card must have rawImageUrl or rawImageKey before grading can start');
    }
    if (card.rawImageKey && !this.storage.isConfigured()) {
      throw new BadRequestException(
        'This card references private object storage (rawImageKey) but S3 is not configured on the API.',
      );
    }

    const active = await this.prisma.gradingJob.findFirst({
      where: { cardId: card.id, status: { in: ACTIVE_JOB } },
    });
    if (active) {
      throw new ConflictException(
        'An active grading job already exists for this card. Wait for it to finish or fail before re-queuing.',
      );
    }

    const publicApi = (
      this.config.get<string>('app.publicApiUrl') ?? 'http://localhost:3000'
    ).replace(/\/$/, '');
    const callbackSecret = this.config.get<string>('app.gradingWebhookSecret') ?? '';
    if (!callbackSecret) {
      throw new BadRequestException(
        'GRADING_WEBHOOK_SECRET must be configured so the Python worker can securely POST results.',
      );
    }

    const job = await this.prisma.$transaction(async (tx) => {
      const created = await tx.gradingJob.create({
        data: {
          cardId: card.id,
          status: GradingJobStatus.QUEUED,
          pythonJobId: null,
        },
      });
      await tx.card.update({
        where: { id: card.id },
        data: { status: CardStatus.QUEUED },
      });
      await tx.order.update({
        where: { id: card.orderId },
        data: { status: OrderStatus.PROCESSING },
      });
      return created;
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'GRADING_JOB_CREATED',
      entityType: 'GradingJob',
      entityId: job.id,
      metadata: { cardId: card.id, queuedAsync: Boolean(this.config.get<boolean>('app.gradingQueue.enabled')) },
    });

    const useQueue =
      Boolean(this.config.get<boolean>('app.gradingQueue.enabled')) && this.gradingQueue;
    if (useQueue) {
      await this.gradingQueue!.add('dispatch', { gradingJobId: job.id });
      return this.prisma.gradingJob.findUnique({ where: { id: job.id } });
    }

    try {
      await this.dispatchPythonForJob(job.id);
      return this.prisma.gradingJob.findUnique({ where: { id: job.id } });
    } catch (err) {
      await this.prisma.$transaction([
        this.prisma.gradingJob.update({
          where: { id: job.id },
          data: {
            status: GradingJobStatus.FAILED,
            errorMessage: err instanceof Error ? err.message : 'Dispatch to worker failed',
            completedAt: new Date(),
          },
        }),
        this.prisma.card.update({
          where: { id: card.id },
          data: { status: CardStatus.FAILED },
        }),
      ]);
      throw err;
    }
  }

  /**
   * Loads the queued job, resolves a worker-reachable image URL (HTTPS or short-lived S3 GET),
   * and submits to the Python service. Safe to call from BullMQ or inline after create().
   */
  async dispatchPythonForJob(gradingJobId: string): Promise<void> {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id: gradingJobId },
      include: { card: { include: { order: true } } },
    });
    if (!job) {
      throw new NotFoundException('Grading job not found');
    }
    if (job.pythonJobId) {
      return;
    }
    if (job.status !== GradingJobStatus.QUEUED) {
      return;
    }

    const card = job.card;
    if (card.deletedAt) {
      await this.failDispatchJob(job.id, card.id, 'Card was deleted before dispatch');
      return;
    }

    let imageUrl: string;
    try {
      imageUrl = await this.resolveWorkerImageUrl(card);
    } catch (e) {
      await this.failDispatchJob(
        job.id,
        card.id,
        e instanceof Error ? e.message : 'Could not resolve image URL for worker',
      );
      return;
    }

    const publicApi = (
      this.config.get<string>('app.publicApiUrl') ?? 'http://localhost:3000'
    ).replace(/\/$/, '');
    const callbackSecret = this.config.get<string>('app.gradingWebhookSecret') ?? '';
    const callbackUrl = `${publicApi}/api/webhooks/grading/complete`;

    try {
      const submission = await this.pythonGrading.submitJob({
        gradingJobId: job.id,
        cardId: card.id,
        imageUrl,
        callbackUrl,
        callbackSecret,
        metadata: {
          title: card.title,
          playerName: card.playerName,
          year: card.year,
          brand: card.brand,
          setName: card.setName,
          cardNumber: card.cardNumber,
        },
      });

      await this.prisma.gradingJob.update({
        where: { id: job.id },
        data: { pythonJobId: submission.pythonJobId },
      });
    } catch (err) {
      await this.prisma.$transaction([
        this.prisma.gradingJob.update({
          where: { id: job.id },
          data: {
            status: GradingJobStatus.FAILED,
            errorMessage: err instanceof Error ? err.message : 'Dispatch to worker failed',
            completedAt: new Date(),
          },
        }),
        this.prisma.card.update({
          where: { id: card.id },
          data: { status: CardStatus.FAILED },
        }),
      ]);
      throw err;
    }
  }

  private async resolveWorkerImageUrl(card: {
    rawImageUrl: string | null;
    rawImageKey: string | null;
  }): Promise<string> {
    if (card.rawImageUrl) {
      return card.rawImageUrl;
    }
    if (card.rawImageKey) {
      this.storage.assertConfigured();
      return this.storage.getPresignedGetUrl(card.rawImageKey);
    }
    throw new BadRequestException('Card has no image reference');
  }

  private async failDispatchJob(gradingJobId: string, cardId: string, message: string) {
    await this.prisma.$transaction([
      this.prisma.gradingJob.update({
        where: { id: gradingJobId },
        data: {
          status: GradingJobStatus.FAILED,
          errorMessage: message,
          completedAt: new Date(),
        },
      }),
      this.prisma.card.update({
        where: { id: cardId },
        data: { status: CardStatus.FAILED },
      }),
    ]);
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id },
      include: { card: { include: { order: true } }, result: true },
    });
    if (!job) throw new NotFoundException('Grading job not found');
    await assertOrderOwnedByActor(this.prisma, job.card.order, actor);
    return job;
  }

  async updateStatus(id: string, dto: UpdateGradingJobStatusDto, actorUserId?: string | null) {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id },
      include: { card: true },
    });
    if (!job) throw new NotFoundException('Grading job not found');

    if (job.status === GradingJobStatus.COMPLETED || job.status === GradingJobStatus.FAILED) {
      throw new ConflictException('This grading job is already in a terminal state');
    }

    const allowed = ALLOWED_TRANSITIONS[job.status] ?? [];
    if (!allowed.includes(dto.status)) {
      throw new BadRequestException(
        `Illegal status transition from ${job.status} to ${dto.status} for grading job ${id}`,
      );
    }

    if (dto.status === GradingJobStatus.COMPLETED) {
      if (!dto.scores) {
        throw new BadRequestException('scores are required to complete a grading job');
      }
      return this.finalizeSuccess(id, dto.scores, actorUserId, 'STAFF_STATUS_PATCH');
    }

    if (dto.status === GradingJobStatus.FAILED) {
      return this.finalizeFailure(id, dto.errorMessage ?? 'Marked failed by operator', actorUserId);
    }

    const now = new Date();
    const data: Prisma.GradingJobUpdateInput = {
      status: dto.status,
      errorMessage: dto.errorMessage ?? null,
    };

    if (dto.status === GradingJobStatus.PROCESSING && !job.startedAt) {
      data.startedAt = now;
    }

    const updatedJob = await this.prisma.gradingJob.update({
      where: { id },
      data,
    });

    const cardStatus = this.mapJobStatusToCardStatus(dto.status);
    if (cardStatus) {
      await this.prisma.card.update({
        where: { id: job.cardId },
        data: { status: cardStatus },
      });
    }

    await this.audit.record({
      userId: actorUserId ?? undefined,
      action: 'GRADING_JOB_STATUS',
      entityType: 'GradingJob',
      entityId: id,
      metadata: { from: job.status, to: dto.status },
    });

    return updatedJob;
  }

  async ingestExternalCompletion(dto: CompleteGradingWebhookDto) {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id: dto.gradingJobId },
      include: { result: true, card: true },
    });
    if (!job) throw new NotFoundException('Grading job not found');

    if (job.result && dto.status === 'COMPLETED') {
      return { id: job.id, status: job.status, idempotent: true };
    }

    if (job.status === GradingJobStatus.COMPLETED && dto.status === 'COMPLETED') {
      return { id: job.id, status: job.status, idempotent: true };
    }
    if (job.status === GradingJobStatus.FAILED && dto.status === 'FAILED') {
      return { id: job.id, status: job.status, idempotent: true };
    }

    if (job.status === GradingJobStatus.FAILED && dto.status === 'COMPLETED') {
      throw new ConflictException('This grading job has already failed and cannot be completed');
    }
    if (job.status === GradingJobStatus.COMPLETED && dto.status === 'FAILED') {
      throw new ConflictException('This grading job is already completed');
    }

    if (dto.status === 'FAILED') {
      return this.finalizeFailure(job.id, dto.errorMessage ?? 'Worker reported failure', null);
    }

    if (!dto.scores) {
      throw new BadRequestException('scores are required when status is COMPLETED');
    }

    return this.finalizeSuccess(job.id, dto.scores, null, 'PYTHON_WEBHOOK', dto.artifacts);
  }

  private async finalizeSuccess(
    jobId: string,
    scores: GradingScoresDto,
    actorUserId: string | null | undefined,
    provenance: string,
    artifacts?: CompleteGradingWebhookDto['artifacts'],
  ) {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id: jobId },
      include: { result: true, card: { include: { order: true } } },
    });
    if (!job) throw new NotFoundException('Grading job not found');
    if (job.result) {
      throw new ConflictException('A grading result already exists for this job');
    }

    const now = new Date();

    const out = await this.prisma.$transaction(async (tx) => {
      const updatedJob = await tx.gradingJob.update({
        where: { id: jobId },
        data: {
          status: GradingJobStatus.COMPLETED,
          errorMessage: null,
          completedAt: now,
          startedAt: job.startedAt ?? now,
        },
      });

      await tx.gradingResult.create({
        data: {
          gradingJobId: jobId,
          cardId: job.cardId,
          edgeScore: scores.edgeScore,
          cornerScore: scores.cornerScore,
          surfaceScore: scores.surfaceScore,
          centeringScore: scores.centeringScore,
          finalGrade: scores.finalGrade,
          confidence: scores.confidence ?? null,
          source: provenance,
          metadata: artifacts ? (artifacts as Prisma.InputJsonValue) : Prisma.JsonNull,
        },
      });

      await tx.card.update({
        where: { id: job.cardId },
        data: {
          status: CardStatus.GRADED,
          edgeScore: scores.edgeScore,
          cornerScore: scores.cornerScore,
          surfaceScore: scores.surfaceScore,
          centeringScore: scores.centeringScore,
          finalGrade: scores.finalGrade,
          confidence: scores.confidence ?? null,
        },
      });

      await tx.report.create({
        data: {
          cardId: job.cardId,
          pdfUrl: artifacts?.pdfUrl ?? null,
          csvUrl: artifacts?.csvUrl ?? null,
          heatmapUrl: artifacts?.heatmapUrl ?? null,
        },
      });

      return updatedJob;
    });

    await this.syncOrderStatusFromCards(job.card.orderId);
    await this.audit.record({
      userId: actorUserId ?? undefined,
      action: 'GRADING_JOB_COMPLETED',
      entityType: 'GradingJob',
      entityId: jobId,
      metadata: { provenance, finalGrade: scores.finalGrade },
    });

    return out;
  }

  private async finalizeFailure(
    jobId: string,
    errorMessage: string,
    actorUserId: string | null | undefined,
  ) {
    const job = await this.prisma.gradingJob.findUnique({
      where: { id: jobId },
      include: { card: true },
    });
    if (!job) throw new NotFoundException('Grading job not found');

    const now = new Date();

    const updated = await this.prisma.$transaction(async (tx) => {
      const j = await tx.gradingJob.update({
        where: { id: jobId },
        data: {
          status: GradingJobStatus.FAILED,
          errorMessage,
          completedAt: now,
        },
      });
      await tx.card.update({
        where: { id: job.cardId },
        data: { status: CardStatus.FAILED },
      });
      return j;
    });

    await this.syncOrderStatusFromCards(job.card.orderId);
    await this.audit.record({
      userId: actorUserId ?? undefined,
      action: 'GRADING_JOB_FAILED',
      entityType: 'GradingJob',
      entityId: jobId,
      metadata: { errorMessage },
    });

    return updated;
  }

  private mapJobStatusToCardStatus(status: GradingJobStatus): CardStatus | null {
    switch (status) {
      case GradingJobStatus.QUEUED:
        return CardStatus.QUEUED;
      case GradingJobStatus.PROCESSING:
        return CardStatus.PROCESSING;
      case GradingJobStatus.COMPLETED:
        return CardStatus.GRADED;
      case GradingJobStatus.FAILED:
        return CardStatus.FAILED;
      default:
        return null;
    }
  }

  private async syncOrderStatusFromCards(orderId: string) {
    const cards = await this.prisma.card.findMany({
      where: { orderId, deletedAt: null },
      select: { status: true },
    });
    if (!cards.length) return;

    const allGraded = cards.every((c) => c.status === CardStatus.GRADED);
    const anyInFlight = cards.some(
      (c) => c.status === CardStatus.QUEUED || c.status === CardStatus.PROCESSING,
    );

    let next: OrderStatus | undefined;
    if (allGraded) {
      next = OrderStatus.COMPLETED;
    } else if (anyInFlight) {
      next = OrderStatus.PROCESSING;
    }

    if (next) {
      await this.prisma.order.update({
        where: { id: orderId },
        data: { status: next },
      });
    }
  }
}
