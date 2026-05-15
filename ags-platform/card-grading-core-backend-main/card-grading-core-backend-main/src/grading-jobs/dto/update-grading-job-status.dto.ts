import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Type } from 'class-transformer';
import {
  IsDefined,
  IsEnum,
  IsOptional,
  IsString,
  ValidateIf,
  ValidateNested,
} from 'class-validator';
import { GradingJobStatus } from '../../common/enums/grading-job-status.enum';
import { GradingScoresDto } from './grading-scores.dto';

export class UpdateGradingJobStatusDto {
  @ApiProperty({ enum: GradingJobStatus })
  @IsEnum(GradingJobStatus)
  status!: GradingJobStatus;

  @ApiPropertyOptional()
  @IsString()
  @IsOptional()
  errorMessage?: string;

  @ApiPropertyOptional({ type: () => GradingScoresDto })
  @ValidateIf((o) => o.status === GradingJobStatus.COMPLETED)
  @IsDefined({ message: 'scores are required when completing a grading job' })
  @ValidateNested()
  @Type(() => GradingScoresDto)
  scores?: GradingScoresDto;
}
