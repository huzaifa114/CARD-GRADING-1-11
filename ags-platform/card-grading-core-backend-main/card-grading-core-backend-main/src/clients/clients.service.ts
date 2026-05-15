import {
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';
import { PrismaService } from '../prisma/prisma.service';
import { CreateClientDto } from './dto/create-client.dto';
import { UpdateClientDto } from './dto/update-client.dto';

@Injectable()
export class ClientsService {
  constructor(
    private readonly prisma: PrismaService,
    private readonly audit: AuditLogsService,
  ) {}

  findAll(actor: AuthenticatedUser) {
    const where: { deletedAt: null; organizationId?: string } = { deletedAt: null };
    if (actor.role === UserRole.STAFF || actor.role === UserRole.DEALER) {
      where.organizationId = actor.organizationId;
    }
    return this.prisma.client.findMany({
      where,
      orderBy: { createdAt: 'desc' },
    });
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const client = await this.prisma.client.findFirst({
      where: { id, deletedAt: null },
      include: { orders: true },
    });
    if (!client) throw new NotFoundException('Client not found');
    await this.assertClientReadable(actor, client);
    return client;
  }

  async create(dto: CreateClientDto, actor: AuthenticatedUser) {
    const existing = await this.prisma.client.findFirst({
      where: { email: dto.email, deletedAt: null },
    });
    if (existing) throw new ConflictException('A client with this email already exists');

    const organizationId = this.resolveOrg(actor, dto.organizationId);

    const created = await this.prisma.client.create({
      data: {
        name: dto.name,
        email: dto.email,
        phone: dto.phone,
        address: dto.address,
        organizationId,
      },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'CLIENT_CREATED',
      entityType: 'Client',
      entityId: created.id,
    });

    return created;
  }

  async update(id: string, dto: UpdateClientDto, actor: AuthenticatedUser) {
    const client = await this.prisma.client.findFirst({ where: { id, deletedAt: null } });
    if (!client) throw new NotFoundException('Client not found');
    await this.assertClientWritable(actor, client);

    const updated = await this.prisma.client.update({ where: { id }, data: dto });

    await this.audit.record({
      userId: actor.userId,
      action: 'CLIENT_UPDATED',
      entityType: 'Client',
      entityId: id,
    });

    return updated;
  }

  async remove(id: string, actor: AuthenticatedUser) {
    const client = await this.prisma.client.findFirst({ where: { id, deletedAt: null } });
    if (!client) throw new NotFoundException('Client not found');
    if (actor.role !== UserRole.ADMIN) {
      throw new ForbiddenException('Only administrators may delete clients');
    }

    await this.prisma.client.update({
      where: { id },
      data: { deletedAt: new Date() },
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'CLIENT_SOFT_DELETED',
      entityType: 'Client',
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

  private async assertClientReadable(
    actor: AuthenticatedUser,
    client: { id: string; organizationId: string; userId: string | null },
  ) {
    if (actor.role === UserRole.ADMIN) return;
    if (client.organizationId !== actor.organizationId) {
      throw new ForbiddenException('Client not found');
    }
    if (actor.role === UserRole.STAFF || actor.role === UserRole.DEALER) {
      return;
    }
    if (actor.role === UserRole.CLIENT) {
      const me = await this.prisma.client.findFirst({
        where: { userId: actor.userId, deletedAt: null },
        select: { id: true },
      });
      if (!me || me.id !== client.id) {
        throw new ForbiddenException('Client not found');
      }
      return;
    }
    throw new ForbiddenException('Client not found');
  }

  private async assertClientWritable(
    actor: AuthenticatedUser,
    client: { organizationId: string },
  ) {
    if (actor.role === UserRole.ADMIN) return;
    if (client.organizationId !== actor.organizationId) {
      throw new ForbiddenException('You cannot modify this client');
    }
    if (actor.role === UserRole.STAFF || actor.role === UserRole.DEALER) {
      return;
    }
    throw new ForbiddenException('You cannot modify this client');
  }
}
