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

## Oturum 3 — Örnek veri setleri
- Ne değişti: `data/make_datasets.py` üç örnek veri seti yazıyor (küçük kafe, çağrı merkezi, personeli az kafe); 34 yeni test dosyaları kontrol ediyor.
- Kavram (CSV ve JSON): CSV düz yazı halinde bir tablodur, her satır bir kayıt. JSON ise "ad: değer" listesi; ayarlar için uygun.
- Kavram (üretici script): 15 dosyayı elle yazmak yerine tarifini yazdık. Bir sayı değişirse tarifi düzeltip script'i yeniden çalıştırırız; aynı tarif hep aynı dosyaları verir.
- Kavram (kapasite): Herkesin `max_hours` toplamı ihtiyaçtan azsa (200 < 237) hiçbir plan tüm saatleri dolduramaz. `cafe_stress` bu durumu bilerek yaratıyor.
- Test sorusu: "Toplam kapasite ihtiyaçtan fazla olsa bile bazı saatler neden yine de boş kalabilir?"

## Oturum 4 — Açık soruların kararları
- Ne değişti: Altı açık soruya karar verdik ve `docs/SPEC.md` dosyasına işledik; kod değişmedi.
- Kavram (kesin ve esnek kural): Kesin kural asla çiğnenmez (11 saat dinlenme). Esnek kural çiğnenebilir ama ceza puanı yazar (minimum saat); böylece tek kişi bütün planı kilitlemez.
- Kavram (ceza büyüklüğü): Cezalar önceliği anlatır: eksik kişi 1000, sorumlusuz saat 300, eksik sözleşme saati 200. Ceza, sorunu düzeltmenin maaşından küçükse program sorunu düzeltmek yerine cezayı seçer.
- Kavram (baseline): Solver'ın ne kadar iyi olduğunu görmek için yanına koyduğumuz basit yöntem. İkisi aynı hedefler için uğraşmazsa karşılaştırma adil olmaz.
- Test sorusu: "Bir çalışanın 1 saatlik eksiğini kapatmak 45 € maaş tutuyor. Ceza 20 € olursa program ne yapar, 200 € olursa ne yapar, neden?"

## Oturum 5 — Hakem (validator)
- Ne değişti: `shiftsolver/validate.py` hazır bir vardiya planını tüm kurallara göre kontrol ediyor; 32 yeni test var. Ceza ayarları da 4. oturumdaki kararlara göre düzeltildi.
- Kavram (bağımsız kontrol): Hakem, planı yapan kodu hiç kullanmaz. Kullansaydı aynı hatayı ikisi birden yapar, kimse fark etmezdi.
- Kavram (geçti/kaldı ve miktar): Kesin kural bozulursa plan kalır. Esnek kuralda ise sadece ne kadar eksik olduğu yazılır; 24 yerine 16 saat çalışan kişi "8 saat eksik" çıkar, plan yine geçer.
- Kavram (sınır testi): Hatalar en çok tam sınırda çıkar. Bu yüzden tam 11 saat dinlenmeyi (geçer) ve 10 saati (kalır) ayrı ayrı denedik.
- Test sorusu: "Solver zaten kurallara uyacak şekilde yazılacaksa ayrıca bir hakeme neden ihtiyacımız var?"

## Oturum 6 — Solver
- Ne değişti: `shiftsolver/model.py` en ucuz haftalık planı buluyor; 32 yeni test var. OR-Tools kütüphanesi kuruldu ve sürümü sabitlendi.
- Kavram (model): Derslerdeki "min Z" ile aynı. Karar değişkeni "bu kişi bu vardiyada çalışıyor mu?" (1 veya 0), Z ise maaşlar + cezalar.
- Kavram (maaş ve ceza): Maaş gerçekten ödenir, ceza yalnızca solver'a önceliği anlatan puandır. Bu yüzden ikisini ayrı yazıyoruz: `cafe_stress` için 3330 € maaş, 48800 ceza puanı.
- Kavram (OPTIMAL ve FEASIBLE): OPTIMAL "daha düşük Z veren plan yok, kanıtladım" demek. FEASIBLE "kurallara uyan bir plan buldum ama en iyisi mi bilmiyorum, süre bitti" demek.
- Test sorusu: "`cafe_stress` için sonuç OPTIMAL ama 44 saat eksik kişi var. Plan hem en iyi hem eksik nasıl olabilir?"

## Oturum 7 — Loader (veri okuyucu)
- Ne değişti: `shiftsolver/loader.py` bir veri klasöründeki beş dosyayı okuyor, kontrol ediyor ve solver'a hazır veriyor; 91 yeni test var.
- Kavram (girdi kontrolü): Solver gelen veriye güvenir. Yanlış veri çoğu zaman hata vermez, sessizce yanlış plan çıkarır; bu yüzden veriyi kapıda kontrol ederiz.
- Kavram (hata ve uyarı): Veri kullanılamıyorsa hata verip dururuz. Veri geçerli ama sonuç kötü olacaksa (kapasite 200, ihtiyaç 237) uyarıp devam ederiz.
- Kavram (metin ve sayı): CSV'den her şey yazı olarak gelir. Bilgisayar için "8" yazısı ile 8 sayısı farklıdır; loader yazıyı sayıya çevirir.
- Test sorusu: "Bir çalışanın pazartesi satırında başlangıç 22, bitiş 6 yazıyor. Loader bunu yakalamasaydı program çöker miydi? Planda ne görürdük?"

## Oturum 8 — Baseline tarifi
- Ne değişti: Baseline artık önce sorumluları yazacak, sonra boş saatleri dolduracak, en son sözleşme saatlerini tamamlayacak. Tarif `docs/SPEC.md` 9. bölümde; kod değişmedi.
- Kavram (açgözlü yöntem, greedy): Her adımda o an en iyi görüneni seçer ve geri dönüp düzeltmez. Hızlıdır, ama erken yaptığı bir seçim sonraki saatleri boş bırakabilir.
- Kavram (taslakla denemek): Hangi sıranın iyi olduğunu tahmin etmek yerine atılacak küçük bir kodla ölçtük. Taslakta eski yüzde kuralı hiçbir veri setinde çalışmadı; 9. oturumda baseline güçlenince `callcenter` için çalışacağı görüldü. Yani taslak fikir verir, son sonucu asıl kod gösterir.
- Test sorusu: "Bir plan ötekinden %10 ucuz ama 20 saat daha fazla eksiği var. Buna neden 'tasarruf' demiyoruz?"

## Oturum 9 — Baseline
- Ne değişti: `shiftsolver/baseline.py` solver kullanmadan, boşlukları sırayla doldurarak plan yapıyor; 50 yeni test var.
- Kavram (eşitlik kuralı, tie-break): İki seçenek aynı derecede iyiyse hangisinin alınacağını söyler. Hep listedeki ilk kişiyi seçince onun haftası erken doldu ve çağrı merkezinde 56 saat eksik kaldı; en az çalışanı seçince 0.
- Kavram (adil rakip): Solver'ı zayıf bir baseline ile karşılaştırırsak olduğundan iyi görünür. Makul bir baseline'a karşı bulunan %1,7 tasarruf, zayıf bir baseline'a karşı bulunan %4'ten daha inandırıcıdır.
- Kavram (bilerek hata koymak): Testlerin işe yaradığını anlamak için koda 43 küçük hata koyduk. Kaçan hatalar, hangi testin eksik olduğunu gösterdi.
- Test sorusu: "Baseline her adımda en ucuz seçeneği alıyor. Buna rağmen haftanın toplamı neden solver'dan pahalı çıkabiliyor?"

## Oturum 10 — Karşılaştırma
- Ne değişti: `shiftsolver/compare.py` solver'ın ve baseline'ın planını yan yana koyuyor ve uygunsa maaş tasarrufunu yüzde olarak veriyor; 24 yeni test var.
- Kavram (adil ölçüm): İki planın eksiklerini de aynı hakem sayar. Herkes kendi eksiğini kendisi saysaydı, farkın plandan mı yoksa sayma yönteminden mi geldiğini bilemezdik.
- Kavram (`None`): "Gösterilecek değer yok" demek, 0 ile aynı şey değil. %0 yazsaydık "ölçtük, fark yok" anlamına gelirdi; oysa `cafe_stress` için söylediğimiz "bu iki plan yüzdeyle kıyaslanmaz".
- Test sorusu: "`cafe_stress` için solver 371 € fazla ödüyor ve yüzde göstermiyoruz. Bu, solver'ın planı daha kötü demek mi? Neden?"

## Oturum 11 — Ekran
- Ne değişti: `app.py` ile projenin bir ekranı oldu: veri seç, düğmeye bas, planı gör. Kendi dosyalarını da yükleyebiliyorsun; 50 yeni test var.
- Kavram (arayüz ve mantık ayrı): `app.py` hiçbir şey hesaplamaz, yalnızca öteki modülleri çağırıp sonucu gösterir. Garson gibi: siparişi alır, tabağı getirir, ama yemek yapmaz.
- Kavram (oturum hafızası, session state): Streamlit her tıklamada sayfayı baştan çalıştırır. Hazır planı hafızada tutmasaydık solver her tıklamada yeniden başlardı.
- Kavram (dışarıdan gelen dosya): Yüklenen dosyaya güvenilmez. Adını, boyutunu ve içeriğini kontrol ederiz; 6 KB'lık dosya bile 1 GB bellek harcatabildiği için kişi ve vardiya çeşidi sayısına da sınır koyduk.
- Test sorusu: "Küçük kafe için plan hazır. Sonra 'Çağrı merkezi'ni seçiyorsun ama düğmeye basmıyorsun. Ekranda eski planı göstermeye devam etseydik ne sorun çıkardı?"

## Oturum 12 — Sayı sınırları
- Ne değişti: `shiftsolver/loader.py` artık her sayıya bir üst sınır koyuyor. Abartılı bir sayı programı kilitlemek yerine, sorunun hangi dosyada ve satırda olduğunu söyleyen bir mesaj veriyor; 25 yeni test var.
- Kavram (üst sınır): 10^300 çağrı da "0 veya daha büyük" kuralına uyuyordu. Erlang C kişileri birer birer saydığı için bu hesap hiç bitmiyordu; en kolay çözüm böyle bir veriyi kapıda durdurmak.
- Kavram (çarpım): Tek tek kabul edilen iki sayı birlikte çok büyük olabilir. 10000 çağrı ve 3600 saniye, aynı anda 10000 görüşme demek; bu yüzden en yoğun saate ayrıca bakıyoruz.
- Kavram (önce test): Testleri koddan önce yazdık ve 41 tanesinin kaldığını gördük. Baştan geçselerdi, hatayı gerçekten yakaladıklarını bilemezdik.
- Test sorusu: "Bir çağrı merkezinde en yoğun saatte 4000 çağrı var ve görüşmeler 10 dakika sürüyor (`aht_sec` 600). İki sayı da kendi sınırının altında. Loader bu veriyi kabul eder mi, neden?"

## Oturum 13 — Saat saat tablo
- Ne değişti: `shiftsolver/coverage.py` haftanın 168 saatinin her birinde kaç kişinin gerektiğini ve kaç kişinin çalıştığını sayıyor. Ekranda bunu takvim gibi renkli bir tabloda, üç yeni sayıda ve iki listede görüyorsun; 48 yeni test var.
- Kavram (ısı haritası, heatmap): Her kutunun rengi bir sayıyı anlatır, böylece sorunlu saat sayılar okunmadan göze çarpar. Renkleri ayırt etmekte zorlananlar da görebilsin diye eksik saatlere ayrıca ▼ koyduk.
- Kavram (neyin yüzdesi?): `cafe_stress` için %57,1, kafenin açık olduğu 84 saatin 48'i demek. Kapalı saatleri de saysaydık %78,6 çıkardı ve plan olduğundan iyi görünürdü.
- Kavram (ilişkiyi test etmek): Aynı derecede iyi birkaç plan olabilir, bu yüzden "fazla tam 25 olmalı" diye test etmedik. Her planda doğru olması gereken kuralı test ettik: çalışan = gereken − eksik + fazla.
- Test sorusu: "`cafe_stress` planında 44 personel-saat eksik, ama aynı planda 7 personel-saat fazla var. Solver bu 7 saati eksik olan saatlere kaydırıp eksiği neden 37'ye indiremiyor?"

## Oturum 14 — Excel dosyası
- Ne değişti: Hazır plan artık ekrandaki düğmeyle dört sayfalık bir Excel dosyası olarak iniyor. Dosyayı `shiftsolver/export.py` hazırlıyor; 57 yeni test var.
- Kavram (değer ve biçim): Hücrede 44000 sayısı durur, "puan" yalnızca görünüşüdür. Hücreye "44.000 puan" diye yazı koysaydık göze aynı görünürdü, ama Excel onu toplayamazdı.
- Kavram (yazı mı, komut mu): Excel `=` ile başlayan yazıyı formül sanıp çalıştırır. Yüklenen dosyada birinin adı `=1+1` ise hücreyi "bu yazıdır" diye işaretliyoruz; dışarıdan gelen yazı komut gibi çalışmamalı.
- Kavram (tek kaynak): Gün adları ve tablo satırları tek yerde duruyor, ekran da Excel de oradan alıyor. İki kopya olsaydı biri değişince öteki eski kalabilirdi.
- Test sorusu: "İndirdiğin Excel dosyasında 'Haftalık plan' sayfasından bir vardiyayı silersen 'Özet' sayfasındaki toplam maaş değişir mi, neden?"

## Oturum 15 — README
- Ne değişti: `README.md` projeyi hiç bilmeyen birine anlatıyor: ne yapıyor, nasıl görünüyor, nasıl çalıştırılıyor. Yayına alma ertelendi ve belgelerdeki "yayında" bilgisi düzeltildi.
- Kavram (temiz kopyada denemek): Kendi bilgisayarında her şey zaten kurulu olduğu için eksik bir adımı fark etmezsin. Komutları boş bir klasörde deneyince Streamlit'in ilk açılışta e-posta sorduğunu gördük.
- Kavram (denenen ve gereken sürüm): Kullandığımız Streamlit en az Python 3.11 istiyor, biz ise yalnızca 3.14 ile denedik. README ikisini ayrı yazıyor, çünkü denemediğimiz şeye "çalışıyor" diyemeyiz.
- Test sorusu: "README'de solver'ın `cafe_stress` için 371 € fazla ödediğini de yazdık. Yalnızca %0,2 ve %1,7 tasarrufu yazsaydık okuyan kişi neyi yanlış anlardı?"
