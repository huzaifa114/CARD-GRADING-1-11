import { Module } from '@nestjs/common';
import { GradingJobsModule } from '../grading-jobs/grading-jobs.module';
import { GradingWebhookController } from './grading-webhook.controller';

@Module({
  imports: [GradingJobsModule],
  controllers: [GradingWebhookController],
})
export class GradingWebhookModule {}
