# Wyniki testów przepływów n8n

Zaliczone: 19/19 (przebieg tecef, klasyfikator: llm)

| Przypadek | Oczekiwano | Otrzymano | Wynik |
|---|---|---|---|
| 01_complaint_pl<br>Reklamacja po polsku | category=complaint, replied=true, forwarded_to=reklamacje@halny.test, classified_by=llm, odpowiedź w jan.kowalski@klient.test, przekazanie w reklamacje@halny.test | category=complaint, replied=true, forwarded_to=reklamacje@halny.test, classified_by=llm, odpowiedź w jan.kowalski@klient.test: jest, przekazanie w reklamacje@halny.test: jest | zaliczony |
| 02_invoice_attachment<br>Prośba o fakturę z załącznikiem | category=invoice, has_attachments=true, forwarded_to=ksiegowosc@halny.test, classified_by=llm, przekazanie w ksiegowosc@halny.test | category=invoice, has_attachments=true, forwarded_to=ksiegowosc@halny.test, classified_by=llm, przekazanie w ksiegowosc@halny.test: jest | zaliczony |
| 03_quote_wholesale<br>Zapytanie o ceny hurtowe | category=quote_request, forwarded_to=sprzedaz@halny.test, classified_by=llm, przekazanie w sprzedaz@halny.test | category=quote_request, forwarded_to=sprzedaz@halny.test, classified_by=llm, przekazanie w sprzedaz@halny.test: jest | zaliczony |
| 04_order_status<br>Kiedy dotrą moje buty | category=order_status, replied=true, forwarded_to=null, classified_by=llm, odpowiedź w anna.nowak@klient.test | category=order_status, replied=true, forwarded_to=null, classified_by=llm, odpowiedź w anna.nowak@klient.test: jest | zaliczony |
| 05_other_trail<br>Pytanie o warunki na szlaku | category=other, replied=true, forwarded_to=null, classified_by=llm, odpowiedź w jan.kowalski@klient.test | category=other, replied=true, forwarded_to=null, classified_by=llm, odpowiedź w jan.kowalski@klient.test: jest | zaliczony |
| 06_complaint_en<br>Reklamacja po angielsku | category=complaint, classified_by=llm | category=complaint, classified_by=llm | zaliczony |
| 07_complaint_html_only<br>Reklamacja tylko w HTML, neutralny temat | category=complaint, classified_by=llm | category=complaint, classified_by=llm | zaliczony |
| 08_empty_subject<br>Pusty temat, reklamacja w treści | category=complaint, replied=true, classified_by=llm, odpowiedź w anna.nowak@klient.test | category=complaint, replied=true, classified_by=llm, odpowiedź w anna.nowak@klient.test: jest | zaliczony |
| 09_auto_replied<br>Autoodpowiedź (Auto-Submitted: auto-replied) | auto_submitted=true, replied=false, classified_by=llm | auto_submitted=true, replied=false, classified_by=llm | zaliczony |
| 10_auto_submitted_no<br>Zwykła wiadomość z nagłówkiem Auto-Submitted: no | auto_submitted=false, replied=true, classified_by=llm, odpowiedź w anna.nowak@klient.test | auto_submitted=false, replied=true, classified_by=llm, odpowiedź w anna.nowak@klient.test: jest | zaliczony |
| 11_noreply_sender<br>Nadawca noreply | replied=false, classified_by=llm | replied=false, classified_by=llm | zaliczony |
| 12_internal_sender<br>Nadawca z domeny firmy (sprzedaz@halny.test) | replied=false, classified_by=llm | replied=false, classified_by=llm | zaliczony |
| 13_reply_limit_24h<br>Limit jednej autoodpowiedzi na 24 h | #1: replied=true, classified_by=llm, odpowiedź w jan.kowalski@klient.test<br>#2: replied=false, classified_by=llm | #1: replied=true, classified_by=llm, odpowiedź w jan.kowalski@klient.test: jest<br>#2: replied=false, classified_by=llm | zaliczony |
| 14_webhook_no_key<br>Webhook bez klucza API | status=403 | status=403 | zaliczony |
| 15_webhook_invalid_key<br>Webhook z błędnym kluczem API | status=403 | status=403 | zaliczony |
| 16_webhook_invalid_json<br>Webhook z niepoprawnym JSON-em | status=422 | status=422 | zaliczony |
| 17_webhook_missing_from<br>Webhook bez pola from | status=400 | status=400 | zaliczony |
| 18_webhook_invalid_from<br>Webhook z niepoprawnym adresem w from | status=400 | status=400 | zaliczony |
| 19_webhook_quote<br>Webhook: poprawne zapytanie ofertowe | status=200, category=quote_request, replied=true, forwarded_to=sprzedaz@halny.test, ticket_id ~ ^T-\d{4}$, classified_by=llm, odpowiedź w anna.nowak@klient.test, przekazanie w sprzedaz@halny.test | status=200, ticket_id=T-0126, category=quote_request, replied=true, forwarded_to=sprzedaz@halny.test, classified_by=llm, odpowiedź w anna.nowak@klient.test: jest, przekazanie w sprzedaz@halny.test: jest | zaliczony |
