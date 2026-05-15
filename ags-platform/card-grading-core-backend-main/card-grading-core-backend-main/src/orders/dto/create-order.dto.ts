import { ApiPropertyOptional } from '@nestjs/swagger';
import { IsEnum, IsOptional, IsString, IsUUID } from 'class-validator';
import { OrderStatus } from '../../common/enums/order-status.enum';

export class CreateOrderDto {
  @ApiPropertyOptional({ description: 'Dealer placing the order' })
  @IsUUID()
  @IsOptional()
  dealerId?: string;

  @ApiPropertyOptional({ description: 'End client the order belongs to' })
  @IsUUID()
  @IsOptional()
  clientId?: string;

  @ApiPropertyOptional({ enum: OrderStatus, default: OrderStatus.PENDING })
  @IsEnum(OrderStatus)
  @IsOptional()
  status?: OrderStatus;

  @ApiPropertyOptional({ description: 'ADMIN only — place order in another tenant' })
  @IsUUID()
  @IsOptional()
  organizationId?: string;

  @ApiPropertyOptional({ example: 'Rush order, please prioritize' })
  @IsString()
  @IsOptional()
  notes?: string;
}
