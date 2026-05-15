import { Injectable } from '@nestjs/common';
import { Prisma, UserRole } from '@prisma/client';
import { assertCardVisibleToActor } from '../common/access/resource-scope';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { paginationParams, PaginationQueryDto } from '../common/dto/pagination-query.dto';
import { PrismaService } from '../prisma/prisma.service';

@Injectable()
export class ReportsService {
  constructor(private readonly prisma: PrismaService) {}

  async findAll(actor: AuthenticatedUser, query: PaginationQueryDto) {
    const { skip, limit, page } = paginationParams(query);

    const orderTenant: Prisma.OrderWhereInput =
      actor.role === UserRole.ADMIN
        ? { deletedAt: null }
        : { deletedAt: null, organizationId: actor.organizationId };

    const where: Prisma.ReportWhereInput = {
      card: {
        deletedAt: null,
        order: orderTenant,
      },
    };

    const [items, total] = await this.prisma.$transaction([
      this.prisma.report.findMany({
        where,
        orderBy: { createdAt: 'desc' },
        skip,
        take: limit,
        include: {
          card: {
            select: {
              id: true,
              title: true,
              finalGrade: true,
              order: {
                select: {
                  id: true,
                  orderNumber: true,
                  client: { select: { id: true, name: true, email: true } },
                  dealer: { select: { id: true, companyName: true } },
                },
              },
            },
          },
        },
      }),
      this.prisma.report.count({ where }),
    ]);

    return { items, total, page, limit };
  }

  async findByCard(cardId: string, actor: AuthenticatedUser) {
    await assertCardVisibleToActor(this.prisma, cardId, actor);

    return this.prisma.report.findMany({
      where: { cardId },
      orderBy: { createdAt: 'desc' },
    });
  }
}
