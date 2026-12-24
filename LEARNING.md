# Learning log — what changed, the concept behind it, one test question.

## Session 1 — Writing the spec
- Changed: wrote docs/SPEC.md; no code yet.
- Concepts: soft vs hard constraints (soft = allowed but penalised, so the solver always returns a roster); Erlang C turns calls/hour + handle time into agents needed; a constraint must be written as math before it becomes code.
- Concept 2: shifts wrap around the week (mod 168) so Sunday night connects to Monday morning.
- Test question: "Why make coverage a soft constraint with a penalty instead of a hard one, and how do you choose the penalty size?"

## Oturum 2 — Personel hesaplayıcı
- Ne değişti: `shiftsolver/requirements.py` saatlik müşteri veya çağrı sayısını gereken kişi sayısına çeviriyor; 48 test bunu kontrol ediyor.
- Kavram (Erlang C): Çağrılar rastgele geldiği için ortalama yüke yetecek kadar kişi yetmez; kuyruk uzamasın diye yedek kapasite gerekir (10 kişilik iş için 14 kişi).
- Kavram (ondalık hata): Bilgisayar 21 / 0.70 işlemini 30.000000000000004 bulur. Yukarı yuvarlamadan önce bu küçük hatayı temizlemezsek boşuna bir kişi fazla planlarız.
- Kavram (test): Cevabını önceden bildiğimiz soruları koda otomatik sorarız; kod bozulursa hemen anlarız.
- Test sorusu: "Kafede müşteri sayısını kişi başı kapasiteye bölmek yeterken, çağrı merkezinde neden Erlang C gerekiyor?"
