import { Injectable } from '@nestjs/common';
import { PrismaService } from '../prisma/prisma.service';
import type { AuthenticatedUser } from '../common/decorators/current-user.decorator';
import { UserRole } from '../common/enums/user-role.enum';

@Injectable()
export class OrganizationsService {
  constructor(private readonly prisma: PrismaService) {}

  findForActor(actor: AuthenticatedUser) {
    if (actor.role === UserRole.ADMIN) {
      return this.prisma.organization.findMany({
        orderBy: { name: 'asc' },
        select: { id: true, name: true, slug: true, createdAt: true },
      });
    }
    return this.prisma.organization.findMany({
      where: { id: actor.organizationId },
      orderBy: { name: 'asc' },
      select: { id: true, name: true, slug: true, createdAt: true },
    });
  }
}
