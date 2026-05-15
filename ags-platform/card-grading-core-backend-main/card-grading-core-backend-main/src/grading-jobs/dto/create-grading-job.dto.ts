import { ApiProperty } from '@nestjs/swagger';
import { IsUUID } from 'class-validator';

export class CreateGradingJobDto {
  @ApiProperty({ description: 'The card to grade' })
  @IsUUID()
  cardId!: string;
}
