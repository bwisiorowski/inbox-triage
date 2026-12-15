CREATE DATABASE halny;

-- Przełączamy się na halny, inaczej tabela wylądowałaby w bazie n8n.
\connect halny

CREATE TABLE email_log (
    id bigserial PRIMARY KEY,
    received_at timestamptz NOT NULL,
    source text NOT NULL,
    sender text NOT NULL,
    subject text NOT NULL DEFAULT '',
    category text NOT NULL,
    classified_by text NOT NULL,
    has_attachments boolean NOT NULL DEFAULT false,
    auto_submitted boolean NOT NULL DEFAULT false,
    replied boolean NOT NULL,
    forwarded_to text -- NULL, gdy mail nie został przekazany
);

CREATE INDEX email_log_sender_received_at_idx ON email_log (sender, received_at);