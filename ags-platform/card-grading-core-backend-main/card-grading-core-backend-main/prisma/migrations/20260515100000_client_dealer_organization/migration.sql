-- Tenant scope for CRM-style entities (dealer/client lists, RBAC)
ALTER TABLE "Client" ADD COLUMN "organizationId" TEXT;
UPDATE "Client" SET "organizationId" = '00000000-0000-4000-8000-000000000001' WHERE "organizationId" IS NULL;
ALTER TABLE "Client" ALTER COLUMN "organizationId" SET NOT NULL;

ALTER TABLE "Dealer" ADD COLUMN "organizationId" TEXT;
UPDATE "Dealer" SET "organizationId" = '00000000-0000-4000-8000-000000000001' WHERE "organizationId" IS NULL;
ALTER TABLE "Dealer" ALTER COLUMN "organizationId" SET NOT NULL;

ALTER TABLE "Client" ADD CONSTRAINT "Client_organizationId_fkey" FOREIGN KEY ("organizationId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;
ALTER TABLE "Dealer" ADD CONSTRAINT "Dealer_organizationId_fkey" FOREIGN KEY ("organizationId") REFERENCES "Organization"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

CREATE INDEX "Client_organizationId_idx" ON "Client"("organizationId");
CREATE INDEX "Dealer_organizationId_idx" ON "Dealer"("organizationId");
