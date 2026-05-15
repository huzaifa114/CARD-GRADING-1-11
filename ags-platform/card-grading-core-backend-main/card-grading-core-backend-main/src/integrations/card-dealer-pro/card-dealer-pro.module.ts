import { Module } from '@nestjs/common';
import { CardDealerProService } from './card-dealer-pro.service';

@Module({
  providers: [CardDealerProService],
  exports: [CardDealerProService],
})
export class CardDealerProModule {}
