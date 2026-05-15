import { Module } from '@nestjs/common';
import { PythonGradingService } from './python-grading.service';

@Module({
  providers: [PythonGradingService],
  exports: [PythonGradingService],
})
export class PythonGradingModule {}
