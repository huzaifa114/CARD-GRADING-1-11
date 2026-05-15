import {
  ConflictException,
  ForbiddenException,
  Injectable,
  NotFoundException,
} from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import * as bcrypt from 'bcrypt';
import { AuditLogsService } from '../audit-logs/audit-logs.service';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { DEFAULT_ORGANIZATION_ID } from '../common/constants/organization';
import { UserRole } from '../common/enums/user-role.enum';
import { PrismaService } from '../prisma/prisma.service';
import { CreateUserDto } from './dto/create-user.dto';
import { UpdateUserDto } from './dto/update-user.dto';

const PUBLIC_FIELDS = {
  id: true,
  name: true,
  email: true,
  role: true,
  isActive: true,
  organizationId: true,
  createdAt: true,
  updatedAt: true,
} as const;

@Injectable()
export class UsersService {
  private static readonly SALT_ROUNDS = 10;

  constructor(
    private readonly prisma: PrismaService,
    private readonly audit: AuditLogsService,
    private readonly config: ConfigService,
  ) {}

  async findAll(actor: AuthenticatedUser) {
    const base = { deletedAt: null };
    const where =
      actor.role === UserRole.STAFF
        ? { ...base, organizationId: actor.organizationId }
        : base;
    return this.prisma.user.findMany({
      where,
      select: PUBLIC_FIELDS,
      orderBy: { createdAt: 'desc' },
    });
  }

  async findOne(id: string, actor: AuthenticatedUser) {
    const user = await this.prisma.user.findFirst({
      where: { id, deletedAt: null },
      select: PUBLIC_FIELDS,
    });
    if (!user) throw new NotFoundException('User not found');
    if (actor.role === UserRole.STAFF && user.organizationId !== actor.organizationId) {
      throw new ForbiddenException('User not found');
    }
    return user;
  }

  async create(dto: CreateUserDto, actor: AuthenticatedUser) {
    const existing = await this.prisma.user.findFirst({
      where: { email: dto.email, deletedAt: null },
    });
    if (existing) throw new ConflictException('Email is already registered');

    const hashed = await bcrypt.hash(dto.password, UsersService.SALT_ROUNDS);

    const organizationId = this.resolveTargetOrganizationId(actor, dto.organizationId);

    const created = await this.prisma.user.create({
      data: {
        name: dto.name,
        email: dto.email,
        password: hashed,
        role: dto.role,
        isActive: dto.isActive ?? true,
        organizationId,
      },
      select: PUBLIC_FIELDS,
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'USER_CREATED',
      entityType: 'User',
      entityId: created.id,
      metadata: { email: dto.email, role: dto.role },
    });

    return created;
  }

  async update(id: string, dto: UpdateUserDto, actor: AuthenticatedUser) {
    await this.findOne(id, actor);

    if (dto.email) {
      const existing = await this.prisma.user.findFirst({
        where: { email: dto.email, deletedAt: null },
      });
      if (existing && existing.id !== id) {
        throw new ConflictException('Email is already in use');
      }
    }

    if (dto.organizationId && actor.role !== UserRole.ADMIN) {
      throw new ForbiddenException('Only administrators may move users between organizations');
    }

    const data: Record<string, unknown> = { ...dto };
    if (dto.password) {
      data.password = await bcrypt.hash(dto.password, UsersService.SALT_ROUNDS);
    }

    const updated = await this.prisma.user.update({
      where: { id },
      data,
      select: PUBLIC_FIELDS,
    });

    await this.audit.record({
      userId: actor.userId,
      action: 'USER_UPDATED',
      entityType: 'User',
      entityId: id,
    });

    return updated;
  }

  async remove(id: string, actor: AuthenticatedUser) {
    await this.findOne(id, actor);
    await this.prisma.user.update({
      where: { id },
      data: { deletedAt: new Date(), isActive: false },
    });
    await this.audit.record({
      userId: actor.userId,
      action: 'USER_SOFT_DELETED',
      entityType: 'User',
      entityId: id,
    });
    return { id, deleted: true };
  }

  private resolveTargetOrganizationId(actor: AuthenticatedUser, dtoOrgId?: string): string {
    const fallback =
      this.config.get<string>('app.defaultOrganizationId') || DEFAULT_ORGANIZATION_ID;

    if (actor.role === UserRole.ADMIN) {
      return dtoOrgId ?? fallback;
    }
    return actor.organizationId;
  }
}
