import { ApiProperty, ApiPropertyOptional } from '@nestjs/swagger';
import { Type } from 'class-transformer';
import {
  IsDefined,
  IsIn,
  IsNumber,
  IsOptional,
  IsString,
  IsUUID,
  Max,
  Min,
  ValidateIf,
  ValidateNested,
} from 'class-validator';

/** Scores required when a grading job completes successfully. */
export class GradingScoresDto {
  @ApiProperty({ minimum: 0, maximum: 10 })
  @IsNumber()
  @Min(0)
  @Max(10)
  edgeScore!: number;

  @ApiProperty({ minimum: 0, maximum: 10 })
  @IsNumber()
  @Min(0)
  @Max(10)
  cornerScore!: number;

  @ApiProperty({ minimum: 0, maximum: 10 })
  @IsNumber()
  @Min(0)
  @Max(10)
  surfaceScore!: number;

  @ApiProperty({ minimum: 0, maximum: 10 })
  @IsNumber()
  @Min(0)
  @Max(10)
  centeringScore!: number;

  @ApiProperty({ minimum: 0, maximum: 10 })
  @IsNumber()
  @Min(0)
  @Max(10)
  finalGrade!: number;

  @ApiPropertyOptional({ minimum: 0, maximum: 1 })
  @IsNumber()
  @Min(0)
  @Max(1)
  @IsOptional()
  confidence?: number;
}

export class CompleteGradingWebhookDto {
  @ApiProperty({ format: 'uuid' })
  @IsUUID()
  gradingJobId!: string;

  @ApiProperty({ enum: ['COMPLETED', 'FAILED'] })
  @IsIn(['COMPLETED', 'FAILED'])
  status!: 'COMPLETED' | 'FAILED';

  @ApiPropertyOptional({ type: () => GradingScoresDto })
  @ValidateIf((o: CompleteGradingWebhookDto) => o.status === 'COMPLETED')
  @IsDefined({ message: 'scores are required when status is COMPLETED' })
  @ValidateNested()
  @Type(() => GradingScoresDto)
  scores?: GradingScoresDto;

  @ApiPropertyOptional()
  @ValidateIf((o: CompleteGradingWebhookDto) => o.status === 'FAILED')
  @IsString()
  @IsOptional()
  errorMessage?: string;

  @ApiPropertyOptional({
    description: 'Optional URLs for generated artifacts (filled when report pipeline exists)',
  })
  @IsOptional()
  artifacts?: {
    pdfUrl?: string;
    csvUrl?: string;
    heatmapUrl?: string;
  };
}
