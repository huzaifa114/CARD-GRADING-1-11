import { Injectable, Logger, ServiceUnavailableException } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';

export interface SubmitJobToPythonInput {
  gradingJobId: string;
  cardId: string;
  imageUrl: string;
  callbackUrl: string;
  callbackSecret: string;
  metadata?: Record<string, unknown>;
}

export interface SubmitJobResult {
  pythonJobId: string;
  status: 'QUEUED';
}

export interface PythonJobStatus {
  pythonJobId: string;
  status: 'QUEUED' | 'PROCESSING' | 'COMPLETED' | 'FAILED';
  errorMessage?: string;
  scores?: {
    edgeScore?: number;
    cornerScore?: number;
    surfaceScore?: number;
    centeringScore?: number;
    finalGrade?: number;
    confidence?: number;
  };
  artifacts?: {
    pdfUrl?: string;
    csvUrl?: string;
    heatmapUrl?: string;
  };
}

@Injectable()
export class PythonGradingService {
  private readonly logger = new Logger(PythonGradingService.name);
  private readonly baseUrl: string;

  constructor(private readonly configService: ConfigService) {
    this.baseUrl = (this.configService.get<string>('app.pythonGrading.url') ?? '').replace(
      /\/$/,
      '',
    );
  }

  /**
   * Submits a job to the grading worker (FastAPI). The worker must POST results to
   * {@link SubmitJobToPythonInput.callbackUrl} with {@link SubmitJobToPythonInput.callbackSecret}.
   * Worker HTTP is not user-authenticated; keep the worker on a private network or behind your API only.
   */
  async submitJob(input: SubmitJobToPythonInput): Promise<SubmitJobResult> {
    if (!this.baseUrl) {
      this.logger.warn(
        'PYTHON_GRADING_URL is not set; job stays queued until a worker is configured or you run the local grading-python service.',
      );
      return {
        pythonJobId: `pending-local-${input.gradingJobId}`,
        status: 'QUEUED',
      };
    }

    const controller = new AbortController();
    const t = setTimeout(() => controller.abort(), 15_000);

    try {
      const res = await fetch(`${this.baseUrl}/v1/jobs`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({
          grading_job_id: input.gradingJobId,
          card_id: input.cardId,
          image_url: input.imageUrl,
          callback_url: input.callbackUrl,
          callback_secret: input.callbackSecret,
          metadata: input.metadata ?? {},
        }),
        signal: controller.signal,
      });

      if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw new ServiceUnavailableException(
          `Python grading worker returned ${res.status}. ${text.slice(0, 500)}`,
        );
      }

      const body = (await res.json()) as { python_job_id?: string; pythonJobId?: string };
      const pythonJobId = body.python_job_id ?? body.pythonJobId;
      if (!pythonJobId || typeof pythonJobId !== 'string') {
        throw new ServiceUnavailableException(
          'Python grading worker response missing python_job_id',
        );
      }

      return { pythonJobId, status: 'QUEUED' };
    } catch (err) {
      if (err instanceof ServiceUnavailableException) throw err;
      this.logger.error(`Failed to reach Python grading worker at ${this.baseUrl}`, err as Error);
      throw new ServiceUnavailableException('Unable to reach the Python grading worker');
    } finally {
      clearTimeout(t);
    }
  }

  async getJobStatus(pythonJobId: string): Promise<PythonJobStatus> {
    if (!this.baseUrl) {
      return { pythonJobId, status: 'QUEUED' };
    }
    const res = await fetch(`${this.baseUrl}/v1/jobs/${encodeURIComponent(pythonJobId)}`);
    if (!res.ok) {
      return { pythonJobId, status: 'QUEUED' };
    }
    return (await res.json()) as PythonJobStatus;
  }

  async cancelJob(pythonJobId: string): Promise<{ pythonJobId: string; cancelled: boolean }> {
    this.logger.log(`Would cancel python job ${pythonJobId} (not implemented against worker)`);
    return { pythonJobId, cancelled: false };
  }
}
