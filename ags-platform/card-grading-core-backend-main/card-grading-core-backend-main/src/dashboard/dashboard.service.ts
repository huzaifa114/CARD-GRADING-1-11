import { Injectable } from '@nestjs/common';
import { CardStatus, OrderStatus, Prisma } from '@prisma/client';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { PrismaService } from '../prisma/prisma.service';

export interface DashboardStats {
  totalOrders: number;
  pendingOrders: number;
  processingOrders: number;
  completedOrders: number;
  totalCards: number;
  gradedCards: number;
  failedCards: number;
}

@Injectable()
export class DashboardService {
  constructor(private readonly prisma: PrismaService) {}

  async getStats(actor: AuthenticatedUser): Promise<DashboardStats> {
    const orderWhere: Prisma.OrderWhereInput = { deletedAt: null };
    const cardWhere: Prisma.CardWhereInput = { deletedAt: null };

    if (actor.role === UserRole.STAFF) {
      orderWhere.organizationId = actor.organizationId;
      cardWhere.order = { deletedAt: null, organizationId: actor.organizationId };
    }

    const [
      totalOrders,
      pendingOrders,
      processingOrders,
      completedOrders,
      totalCards,
      gradedCards,
      failedCards,
    ] = await Promise.all([
      this.prisma.order.count({ where: orderWhere }),
      this.prisma.order.count({ where: { ...orderWhere, status: OrderStatus.PENDING } }),
      this.prisma.order.count({ where: { ...orderWhere, status: OrderStatus.PROCESSING } }),
      this.prisma.order.count({ where: { ...orderWhere, status: OrderStatus.COMPLETED } }),
      this.prisma.card.count({ where: cardWhere }),
      this.prisma.card.count({ where: { ...cardWhere, status: CardStatus.GRADED } }),
      this.prisma.card.count({ where: { ...cardWhere, status: CardStatus.FAILED } }),
    ]);

    return {
      totalOrders,
      pendingOrders,
      processingOrders,
      completedOrders,
      totalCards,
      gradedCards,
      failedCards,
    };
  }
}
