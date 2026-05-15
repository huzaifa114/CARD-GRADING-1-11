import { PrismaClient, UserRole } from '@prisma/client';
import * as bcrypt from 'bcrypt';
import * as dotenv from 'dotenv';

dotenv.config();

const prisma = new PrismaClient();

const DEFAULT_ORG_ID = '00000000-0000-4000-8000-000000000001';

async function main() {
  await prisma.organization.upsert({
    where: { id: DEFAULT_ORG_ID },
    create: {
      id: DEFAULT_ORG_ID,
      name: 'Default Organization',
      slug: 'default',
    },
    update: { name: 'Default Organization' },
  });

  const adminEmail = process.env.SEED_ADMIN_EMAIL ?? 'admin@cardgrading.local';
  const adminPassword = process.env.SEED_ADMIN_PASSWORD ?? 'Admin@12345';
  const adminName = process.env.SEED_ADMIN_NAME ?? 'System Administrator';
  const demoPassword = process.env.SEED_DEMO_PASSWORD ?? 'TestDemo@2026';

  const adminExisting = await prisma.user.findFirst({
    where: { email: adminEmail, deletedAt: null },
  });
  if (!adminExisting) {
    const hashed = await bcrypt.hash(adminPassword, 10);
    await prisma.user.create({
      data: {
        name: adminName,
        email: adminEmail,
        password: hashed,
        role: UserRole.ADMIN,
        isActive: true,
        organizationId: DEFAULT_ORG_ID,
      },
    });
    console.log(`[seed] Created ADMIN: ${adminEmail} / ${adminPassword}`);
  } else {
    if (!adminExisting.organizationId) {
      await prisma.user.update({
        where: { id: adminExisting.id },
        data: { organizationId: DEFAULT_ORG_ID },
      });
    }
    console.log(`[seed] ADMIN already exists: ${adminEmail}`);
  }

  type Demo = {
    email: string;
    name: string;
    role: UserRole;
    dealer?: { companyName: string };
    client?: boolean;
  };

  const demos: Demo[] = [
    { email: 'staff@demo.cardgrading.local', name: 'Demo Staff', role: UserRole.STAFF },
    {
      email: 'dealer@demo.cardgrading.local',
      name: 'Demo Dealer',
      role: UserRole.DEALER,
      dealer: { companyName: 'Demo Cards Wholesale' },
    },
    {
      email: 'client@demo.cardgrading.local',
      name: 'Demo Client',
      role: UserRole.CLIENT,
      client: true,
    },
  ];

  for (const d of demos) {
    const exists = await prisma.user.findFirst({
      where: { email: d.email, deletedAt: null },
    });
    if (exists) {
      console.log(`[seed] Skip (exists): ${d.email}`);
      continue;
    }

    const hashed = await bcrypt.hash(demoPassword, 10);
    const user = await prisma.user.create({
      data: {
        name: d.name,
        email: d.email,
        password: hashed,
        role: d.role,
        isActive: true,
        organizationId: DEFAULT_ORG_ID,
      },
    });

    if (d.dealer) {
      await prisma.dealer.create({
        data: {
          companyName: d.dealer.companyName,
          contactName: d.name,
          email: d.email,
          organizationId: DEFAULT_ORG_ID,
          userId: user.id,
        },
      });
    }

    if (d.client) {
      await prisma.client.create({
        data: {
          name: d.name,
          email: d.email,
          organizationId: DEFAULT_ORG_ID,
          userId: user.id,
        },
      });
    }

    console.log(`[seed] Created ${d.role}: ${d.email} / ${demoPassword}`);
  }

  console.log('');
  console.log('[seed] ─── Quick login reference (change in production) ───');
  console.log(`  ADMIN:  ${adminEmail}`);
  console.log(`          password: ${adminPassword}  (SEED_ADMIN_PASSWORD)`);
  console.log(`  STAFF / DEALER / CLIENT demo password: ${demoPassword}  (SEED_DEMO_PASSWORD)`);
  console.log('  staff@demo.cardgrading.local');
  console.log('  dealer@demo.cardgrading.local');
  console.log('  client@demo.cardgrading.local');
  console.log('[seed] ─────────────────────────────────────────────────────');
}

main()
  .catch((e) => {
    console.error('[seed] failed:', e);
    process.exit(1);
  })
  .finally(async () => {
    await prisma.$disconnect();
  });
