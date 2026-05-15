import { BadRequestException, ForbiddenException, Injectable, NotFoundException } from '@nestjs/common';
import { assertOrderOwnedByActor, cardListWhereForActor } from '../common/access/resource-scope';
import { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { CardStatus } from '../common/enums/card-status.enum';
import { paginationParams, PaginationQueryDto } from '../common/dto/pagination-query.dto';
import { PrismaService } from '../prisma/prisma.service';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import { CreateCardDto } from './dto/create-card.dto';
import { UpdateCardDto } from './dto/update-card.dto';

@Injectable()
export class CardsService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly audit: AuditLogsService,
  ) {}

  async findAll(actor: AuthenticatedUser, query: PaginationQueryDto) {
    const { skip, limit } = paginationParams(query);
    const where = await cardListWhereForActor(this.prisma, actor);

    const [items, total] = await this.prisma.$transaction([
      this.prisma.card.findMany({
        where,
        orderBy: { createdAt: 'desc' },
        skip,
        take: limit,
        include: {
          order: { select: { id: true, orderNumber: true, status: true } },
        },
      }),
      this.prisma.card.count({ where }),
    ]);

    return { items, total, page: query.page ?? 1, limit };
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id, deletedAt: null },
      include: {
        order: true,
        gradingJobs: { orderBy: { createdAt: 'desc' } },
        reports: { orderBy: { createdAt: 'desc' } },
        gradingResults: { orderBy: { createdAt: 'desc' }, take: 5 },
      },
    });
    if (!card) throw new NotFoundException('Card not found');
    await assertOrderOwnedByActor(this.prisma, card.order, actor);
    return card;
  }

  async create(dto: CreateCardDto, actor: AuthenticatedUser) {
    if (!dto.rawImageUrl && !dto.rawImageKey) {
      throw new BadRequestException('Provide rawImageUrl or rawImageKey for the scan asset');
    }

    const order = await this.prisma.order.findFirst({ where: { id: dto.orderId, deletedAt: null } });
    if (!order) throw new NotFoundException('Order not found');
    await assertOrderOwnedByActor(this.prisma, order, actor);

    if (actor.role === UserRole.CLIENT) {
      throw new ForbiddenException('Clients cannot create cards directly');
    }

    const card = await this.prisma.card.create({
      data: {
        orderId: dto.orderId,
        title: dto.title,
        playerName: dto.playerName,
        year: dto.year,
        brand: dto.brand,
        setName: dto.setName,
        cardNumber: dto.cardNumber,
        rawImageUrl: dto.rawImageUrl ?? null,
        rawImageKey: dto.rawImageKey ?? null,
        processedImageUrl: dto.processedImageUrl ?? null,
      },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'CARD_CREATED',
      entityType: 'Card',
      entityId: card.id,
      metadata: { orderId: dto.orderId },
    });

    return card;
  }

  async update(id: string, dto: UpdateCardDto, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id, deletedAt: null },
      include: { order: true },
    });
    if (!card) throw new NotFoundException('Card not found');
    await assertOrderOwnedByActor(this.prisma, card.order, actor);
    const updated = await this.prisma.card.update({ where: { id }, data: dto });
    await this.audit.record({
      userId: actor.userId,
      action: 'CARD_UPDATED',
      entityType: 'Card',
      entityId: id,
    });
    return updated;
  }

  async updateStatus(id: string, status: CardStatus, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id, deletedAt: null },
      include: { order: true },
    });
    if (!card) throw new NotFoundException('Card not found');
    await assertOrderOwnedByActor(this.prisma, card.order, actor);
    return this.prisma.card.update({ where: { id }, data: { status } });
  }

  async remove(id: string, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id, deletedAt: null },
      include: { order: true },
    });
    if (!card) throw new NotFoundException('Card not found');
    await assertOrderOwnedByActor(this.prisma, card.order, actor);
    await this.prisma.card.update({
      where: { id },
      data: { deletedAt: new Date() },
    });
    await this.audit.record({
      userId: actor.userId,
      action: 'CARD_SOFT_DELETED',
      entityType: 'Card',
      entityId: id,
    });
    return { id, deleted: true };
  }

  async gradingResult(id: string, actor: AuthenticatedUser) {
    const card = await this.prisma.card.findFirst({
      where: { id, deletedAt: null },
      include: { order: true },
    });
    if (!card) throw new NotFoundException('Card not found');
    await assertOrderOwnedByActor(this.prisma, card.order, actor);

    const latest = await this.prisma.gradingResult.findFirst({
      where: { cardId: id },
      orderBy: { createdAt: 'desc' },
    });

    const reports = await this.prisma.report.findMany({
      where: { cardId: id },
      orderBy: { createdAt: 'desc' },
      take: 1,
      select: { pdfUrl: true, csvUrl: true, heatmapUrl: true, createdAt: true },
    });

    return {
      cardId: card.id,
      title: card.title,
      status: card.status,
      latestResult: latest,
      denormalizedScoresOnCard: {
        edgeScore: card.edgeScore,
        cornerScore: card.cornerScore,
        surfaceScore: card.surfaceScore,
        centeringScore: card.centeringScore,
        finalGrade: card.finalGrade,
        confidence: card.confidence,
      },
      processedImageUrl: card.processedImageUrl,
      reports,
    };
  }
}
