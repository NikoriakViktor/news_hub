BEGIN;
--
-- Add field due_date to note
--
ALTER TABLE "hello_app_note" ADD COLUMN "due_date" date NULL;
COMMIT;
