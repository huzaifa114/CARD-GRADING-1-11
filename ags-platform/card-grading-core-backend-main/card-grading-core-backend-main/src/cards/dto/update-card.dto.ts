import { OmitType, PartialType } from '@nestjs/swagger';
import { CreateCardDto } from './create-card.dto';

class CreateCardWithoutOrderId extends OmitType(CreateCardDto, ['orderId'] as const) {}

/**
 * Metadata updates only. Grading scores are written exclusively by the grading completion pipeline
 * (webhook or controlled status update) and stored as immutable {@link GradingResult} rows.
 */
export class UpdateCardDto extends PartialType(CreateCardWithoutOrderId) {}
