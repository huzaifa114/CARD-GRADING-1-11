import { ApiProperty } from '@nestjs/swagger';
import { IsEnum } from 'class-validator';
import { CardStatus } from '../../common/enums/card-status.enum';

export class UpdateCardStatusDto {
  @ApiProperty({ enum: CardStatus })
  @IsEnum(CardStatus)
  status!: CardStatus;
}
