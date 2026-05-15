import { BullModule } from '@nestjs/bullmq';
import { Module } from '@nestjs/common';
import { PythonGradingModule } from '../integrations/python-grading/python-grading.module';
import { StorageModule } from '../storage/storage.module';
import { GradingDispatchProcessor } from './grading-dispatch.processor';
import { GRADING_DISPATCH_QUEUE } from './grading-jobs.constants';
import { GradingJobsController } from './grading-jobs.controller';
import { GradingJobsService } from './grading-jobs.service';

const disableBull = process.env.DISABLE_BULLMQ === 'true';

@Module({
  imports: [
    ...(disableBull ? [] : [BullModule.registerQueue({ name: GRADING_DISPATCH_QUEUE })]),
    PythonGradingModule,
    StorageModule,
  ],
  controllers: [GradingJobsController],
  providers: [GradingJobsService, ...(disableBull ? [] : [GradingDispatchProcessor])],
  exports: [GradingJobsService],
})
export class GradingJobsModule {}
