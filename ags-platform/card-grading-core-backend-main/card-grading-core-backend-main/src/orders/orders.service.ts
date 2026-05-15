import { BadRequestException, Injectable, NotFoundException } from '@nestjs/common';
import { Prisma } from '@prisma/client';
import { assertOrderOwnedByActor, orderListWhereForActor } from '../common/access/resource-scope';
import { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { paginationParams, PaginationQueryDto } from '../common/dto/pagination-query.dto';
import { generateOrderNumber } from '../common/utils/order-number.util';
import { PrismaService } from '../prisma/prisma.service';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import { CreateOrderDto } from './dto/create-order.dto';
import { UpdateOrderDto } from './dto/update-order.dto';

@Injectable()
export class OrdersService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly audit: AuditLogsService,
  ) {}

  async findAll(actor: AuthenticatedUser, query: PaginationQueryDto) {
    const { skip, limit } = paginationParams(query);
    const scope = await orderListWhereForActor(this.prisma, actor);
    const where: Prisma.OrderWhereInput = scope;

    const [items, total] = await this.prisma.$transaction([
      this.prisma.order.findMany({
        where,
        orderBy: { createdAt: 'desc' },
        skip,
        take: limit,
        include: {
          dealer: { select: { id: true, companyName: true, contactName: true } },
          client: { select: { id: true, name: true, email: true } },
          _count: { select: { cards: true } },
        },
      }),
      this.prisma.order.count({ where }),
    ]);

    return {
      items,
      total,
      page: query.page ?? 1,
      limit,
    };
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const order = await this.prisma.order.findFirst({
      where: { id, deletedAt: null },
      include: {
        dealer: true,
        client: true,
        cards: { where: { deletedAt: null } },
      },
    });
    if (!order) throw new NotFoundException('Order not found');
    await assertOrderOwnedByActor(this.prisma, order, actor);
    return order;
  }

  async create(dto: CreateOrderDto, actor: AuthenticatedUser) {
    let dealerId = dto.dealerId ?? null;
    let clientId = dto.clientId ?? null;

    if (actor.role === UserRole.DEALER) {
      const dealer = await this.prisma.dealer.findFirst({
        where: { userId: actor.userId, deletedAt: null },
        select: { id: true },
      });
      if (!dealer) {
        throw new BadRequestException(
          'Your user account is not linked to a dealer profile. Ask an administrator to link your dealer record.',
        );
      }
      dealerId = dealer.id;
    } else if (actor.role === UserRole.CLIENT) {
      const client = await this.prisma.client.findFirst({
        where: { userId: actor.userId, deletedAt: null },
        select: { id: true },
      });
      if (!client) {
        throw new BadRequestException(
          'Your user account is not linked to a client profile. Contact support.',
        );
      }
      clientId = client.id;
    }

    if (!dealerId && !clientId) {
      throw new BadRequestException(
        'Each order must reference at least a dealer or a client so it is not orphaned.',
      );
    }

    let organizationId = actor.organizationId;
    if (actor.role === UserRole.ADMIN && dto.organizationId) {
      organizationId = dto.organizationId;
    }

    const order = await this.prisma.order.create({
      data: {
        orderNumber: generateOrderNumber(),
        organizationId,
        dealerId,
        clientId,
        status: dto.status,
        notes: dto.notes,
      },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'ORDER_CREATED',
      entityType: 'Order',
      entityId: order.id,
      metadata: { organizationId },
    });

    return order;
  }

  async update(id: string, dto: UpdateOrderDto, actor: AuthenticatedUser) {
    const order = await this.prisma.order.findFirst({ where: { id, deletedAt: null } });
    if (!order) throw new NotFoundException('Order not found');
    await assertOrderOwnedByActor(this.prisma, order, actor);
    const updated = await this.prisma.order.update({ where: { id }, data: dto });
    await this.audit.record({
      userId: actor.userId,
      action: 'ORDER_UPDATED',
      entityType: 'Order',
      entityId: id,
      metadata: { fields: Object.keys(dto) },
    });
    return updated;
  }

  async remove(id: string, actor: AuthenticatedUser) {
    const order = await this.prisma.order.findFirst({ where: { id, deletedAt: null } });
    if (!order) throw new NotFoundException('Order not found');
    await assertOrderOwnedByActor(this.prisma, order, actor);
    await this.prisma.order.update({
      where: { id },
      data: { deletedAt: new Date() },
    });
    await this.audit.record({
      userId: actor.userId,
      action: 'ORDER_SOFT_DELETED',
      entityType: 'Order',
      entityId: id,
    });
    return { id, deleted: true };
  }

  async listCards(orderId: string, actor: AuthenticatedUser) {
    await this.findOne(orderId, actor);
    return this.prisma.card.findMany({
      where: { orderId, deletedAt: null },
      orderBy: { createdAt: 'asc' },
    });
  }
}
