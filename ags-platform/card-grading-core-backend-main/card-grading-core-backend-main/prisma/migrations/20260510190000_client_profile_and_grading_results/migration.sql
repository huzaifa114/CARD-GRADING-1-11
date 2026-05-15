-- Link registered users to client CRM profiles (1:1)
ALTER TABLE "Client" ADD COLUMN     "userId" TEXT;
CREATE UNIQUE INDEX "Client_userId_key" ON "Client"("userId");
CREATE INDEX "Client_userId_idx" ON "Client"("userId");
ALTER TABLE "Client" ADD CONSTRAINT "Client_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- Immutable grading snapshots (provenance per job)
CREATE TABLE "GradingResult" (
    "id" TEXT NOT NULL,
    "gradingJobId" TEXT NOT NULL,
    "cardId" TEXT NOT NULL,
    "edgeScore" DOUBLE PRECISION NOT NULL,
    "cornerScore" DOUBLE PRECISION NOT NULL,
    "surfaceScore" DOUBLE PRECISION NOT NULL,
    "centeringScore" DOUBLE PRECISION NOT NULL,
    "finalGrade" DOUBLE PRECISION NOT NULL,
    "confidence" DOUBLE PRECISION,
    "source" TEXT NOT NULL DEFAULT 'PYTHON_WEBHOOK_V1',
    "metadata" JSONB,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "GradingResult_pkey" PRIMARY KEY ("id")
);

CREATE UNIQUE INDEX "GradingResult_gradingJobId_key" ON "GradingResult"("gradingJobId");
CREATE INDEX "GradingResult_cardId_idx" ON "GradingResult"("cardId");
CREATE INDEX "GradingResult_createdAt_idx" ON "GradingResult"("createdAt");

ALTER TABLE "GradingResult" ADD CONSTRAINT "GradingResult_gradingJobId_fkey" FOREIGN KEY ("gradingJobId") REFERENCES "GradingJob"("id") ON DELETE CASCADE ON UPDATE CASCADE;
ALTER TABLE "GradingResult" ADD CONSTRAINT "GradingResult_cardId_fkey" FOREIGN KEY ("cardId") REFERENCES "Card"("id") ON DELETE CASCADE ON UPDATE CASCADE;
