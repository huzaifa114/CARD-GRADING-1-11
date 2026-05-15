import { Processor, WorkerHost } from '@nestjs/bullmq';
import { Logger } from '@nestjs/common';
import type { Job } from 'bullmq';
import { GRADING_DISPATCH_QUEUE } from './grading-jobs.constants';
import { GradingJobsService } from './grading-jobs.service';

@Processor(GRADING_DISPATCH_QUEUE)
export class GradingDispatchProcessor extends WorkerHost {
  private readonly logger = new Logger(GradingDispatchProcessor.name);

  constructor(private readonly gradingJobs: GradingJobsService) {
    super();
  }

  async process(job: Job<{ gradingJobId: string }>): Promise<void> {
    this.logger.log(`Dispatch grading job ${job.data.gradingJobId} (bull job ${job.id})`);
    await this.gradingJobs.dispatchPythonForJob(job.data.gradingJobId);
  }
}
