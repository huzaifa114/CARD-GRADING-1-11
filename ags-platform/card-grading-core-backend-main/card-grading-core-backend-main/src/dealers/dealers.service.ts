import {
  BadRequestException,
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { PrismaService } from '../prisma/prisma.service';
import { CreateDealerDto } from './dto/create-dealer.dto';
import { UpdateDealerDto } from './dto/update-dealer.dto';

@Injectable()
export class DealersService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly audit: AuditLogsService,
  ) {}

  findAll(actor: AuthenticatedUser) {
    const where: { deletedAt: null; organizationId?: string } = { deletedAt: null };
    if (actor.role === UserRole.STAFF) {
      where.organizationId = actor.organizationId;
    }
    return this.prisma.dealer.findMany({
      where,
      orderBy: { createdAt: 'desc' },
      include: { user: { select: { id: true, name: true, email: true, role: true } } },
    });
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const dealer = await this.prisma.dealer.findFirst({
      where: { id, deletedAt: null },
      include: {
        user: { select: { id: true, name: true, email: true, role: true } },
        orders: true,
      },
    });
    if (!dealer) throw new NotFoundException('Dealer not found');
    await this.assertDealerReadable(actor, dealer);
    return dealer;
  }

  async create(dto: CreateDealerDto, actor: AuthenticatedUser) {
    const existing = await this.prisma.dealer.findFirst({
      where: { email: dto.email, deletedAt: null },
    });
    if (existing) throw new ConflictException('A dealer with this email already exists');

    const organizationId = this.resolveOrg(actor, dto.organizationId);

    if (dto.userId) {
      const user = await this.prisma.user.findFirst({
        where: { id: dto.userId, deletedAt: null },
      });
      if (!user) throw new BadRequestException('Linked user not found');
      if (user.organizationId !== organizationId) {
        throw new BadRequestException('Linked user must belong to the same organization');
      }
    }

    const created = await this.prisma.dealer.create({
      data: {
        companyName: dto.companyName,
        contactName: dto.contactName,
        email: dto.email,
        phone: dto.phone,
        address: dto.address,
        userId: dto.userId ?? null,
        organizationId,
      },
      include: { user: { select: { id: true, name: true, email: true, role: true } } },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'DEALER_CREATED',
      entityType: 'Dealer',
      entityId: created.id,
    });

    return created;
  }

  async update(id: string, dto: UpdateDealerDto, actor: AuthenticatedUser) {
    const dealer = await this.prisma.dealer.findFirst({ where: { id, deletedAt: null } });
    if (!dealer) throw new NotFoundException('Dealer not found');
    await this.assertDealerWritable(actor, dealer);

    const updated = await this.prisma.dealer.update({
      where: { id },
      data: dto,
      include: { user: { select: { id: true, name: true, email: true, role: true } } },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'DEALER_UPDATED',
      entityType: 'Dealer',
      entityId: id,
    });

    return updated;
  }

  async remove(id: string, actor: AuthenticatedUser) {
    const dealer = await this.prisma.dealer.findFirst({ where: { id, deletedAt: null } });
    if (!dealer) throw new NotFoundException('Dealer not found');
    if (actor.role !== UserRole.ADMIN) {
      throw new ForbiddenException('Only administrators may delete dealers');
    }

    await this.prisma.dealer.update({
      where: { id },
      data: { deletedAt: new Date() },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'DEALER_SOFT_DELETED',
      entityType: 'Dealer',
      entityId: id,
    });

    return { id, deleted: true };
  }

  private resolveOrg(actor: AuthenticatedUser, dtoOrg?: string): string {
    if (actor.role === UserRole.ADMIN) {
      return dtoOrg ?? actor.organizationId;
    }
    return actor.organizationId;
  }

  private async assertDealerReadable(
    actor: AuthenticatedUser,
    dealer: { id: string; organizationId: string; userId: string | null },
  ) {
    if (actor.role === UserRole.ADMIN) return;
    if (dealer.organizationId !== actor.organizationId) {
      throw new ForbiddenException('Dealer not found');
    }
    if (actor.role === UserRole.STAFF) {
      return;
    }
    if (actor.role === UserRole.DEALER) {
      const me = await this.prisma.dealer.findFirst({
        where: { userId: actor.userId, deletedAt: null },
        select: { id: true },
      });
      if (!me || me.id !== dealer.id) {
        throw new ForbiddenException('Dealer not found');
      }
      return;
    }
    throw new ForbiddenException('Dealer not found');
  }

  private async assertDealerWritable(
    actor: AuthenticatedUser,
    dealer: { organizationId: string },
  ) {
    if (actor.role === UserRole.ADMIN) return;
    if (dealer.organizationId !== actor.organizationId) {
      throw new ForbiddenException('You cannot modify this dealer');
    }
    if (actor.role === UserRole.STAFF) {
      return;
    }
    throw new ForbiddenException('You cannot modify this dealer');
  }
}
