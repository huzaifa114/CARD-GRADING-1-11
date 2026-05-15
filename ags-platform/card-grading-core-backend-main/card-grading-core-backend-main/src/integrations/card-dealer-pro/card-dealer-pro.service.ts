import { Injectable, Logger } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';

/**
 * Placeholder service for the Card Dealer Pro integration.
 *
 * The actual integration (orders sync, inventory, listing pushes, etc.) will
 * be implemented later. The methods below are intentionally simple stubs.
 */
@Injectable()
export class CardDealerProService {
  private readonly logger = new Logger(CardDealerProService.name);
  private readonly baseUrl: string;
  private readonly apiKey: string;

  constructor(private readonly configService: ConfigService) {
    this.baseUrl = this.configService.get<string>('app.cardDealerPro.baseUrl') ?? '';
    this.apiKey = this.configService.get<string>('app.cardDealerPro.apiKey') ?? '';
  }

  isConfigured(): boolean {
    return Boolean(this.baseUrl && this.apiKey);
  }

  async pushGradedCard(cardId: string, payload: Record<string, unknown>): Promise<void> {
    this.logger.log(
      `[placeholder] Would push graded card ${cardId} to Card Dealer Pro at ${this.baseUrl}`,
    );
    // Implement HTTP call when real credentials/endpoint are available.
    void payload;
  }
}
