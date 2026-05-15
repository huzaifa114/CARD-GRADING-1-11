import { ForbiddenException, NotFoundException } from '@nestjs/common';
import type { Order } from '@prisma/client';
import { Prisma, UserRole } from '@prisma/client';
import { AuthenticatedUser } from '../decorators/current-user.decorator';
import { PrismaService } from '../../prisma/prisma.service';

const NO_ROWS: Prisma.CardWhereInput = { id: { in: [] } };
const NO_ORDERS: Prisma.OrderWhereInput = { id: { in: [] } };

const activeOrder: Prisma.OrderWhereInput = { deletedAt: null };
const activeCard: Prisma.CardWhereInput = { deletedAt: null };

export async function orderListWhereForActor(
  prisma: PrismaService,
  actor: AuthenticatedUser,
): Promise<Prisma.OrderWhereInput> {
  if (actor.role === UserRole.ADMIN) {
    return activeOrder;
  }

  if (actor.role === UserRole.STAFF) {
    return { ...activeOrder, organizationId: actor.organizationId };
  }

  if (actor.role === UserRole.DEALER) {
    const dealer = await prisma.dealer.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!dealer) return NO_ORDERS;
    return {
      ...activeOrder,
      organizationId: actor.organizationId,
      dealerId: dealer.id,
    };
  }

  if (actor.role === UserRole.CLIENT) {
    const client = await prisma.client.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!client) return NO_ORDERS;
    return {
      ...activeOrder,
      organizationId: actor.organizationId,
      clientId: client.id,
    };
  }

  return NO_ORDERS;
}

export async function cardListWhereForActor(
  prisma: PrismaService,
  actor: AuthenticatedUser,
): Promise<Prisma.CardWhereInput> {
  if (actor.role === UserRole.ADMIN) {
    return activeCard;
  }

  if (actor.role === UserRole.STAFF) {
    return {
      ...activeCard,
      order: {
        deletedAt: null,
        organizationId: actor.organizationId,
      },
    };
  }

  if (actor.role === UserRole.DEALER) {
    const dealer = await prisma.dealer.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!dealer) return NO_ROWS;
    return {
      ...activeCard,
      order: {
        deletedAt: null,
        organizationId: actor.organizationId,
        dealerId: dealer.id,
      },
    };
  }

  if (actor.role === UserRole.CLIENT) {
    const client = await prisma.client.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!client) return NO_ROWS;
    return {
      ...activeCard,
      order: {
        deletedAt: null,
        organizationId: actor.organizationId,
        clientId: client.id,
      },
    };
  }

  return NO_ROWS;
}

export async function assertOrderOwnedByActor(
  prisma: PrismaService,
  order: Order,
  actor: AuthenticatedUser,
): Promise<void> {
  if (order.deletedAt) {
    throw new NotFoundException('Order not found');
  }

  if (actor.role === UserRole.ADMIN) {
    return;
  }

  if (order.organizationId !== actor.organizationId) {
    throw new ForbiddenException('You cannot access this order');
  }

  if (actor.role === UserRole.STAFF) {
    return;
  }

  if (actor.role === UserRole.DEALER) {
    const dealer = await prisma.dealer.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!dealer || order.dealerId !== dealer.id) {
      throw new ForbiddenException('You cannot access this order');
    }
    return;
  }

  if (actor.role === UserRole.CLIENT) {
    const client = await prisma.client.findFirst({
      where: { userId: actor.userId, deletedAt: null },
      select: { id: true },
    });
    if (!client || order.clientId !== client.id) {
      throw new ForbiddenException('You cannot access this order');
    }
    return;
  }

  throw new ForbiddenException('You cannot access this order');
}

export async function assertCardVisibleToActor(
  prisma: PrismaService,
  cardId: string,
  actor: AuthenticatedUser,
) {
  const card = await prisma.card.findFirst({
    where: { id: cardId, deletedAt: null },
    include: { order: true },
  });
  if (!card) {
    throw new NotFoundException('Card not found');
  }
  await assertOrderOwnedByActor(prisma, card.order, actor);
  return card;
}
