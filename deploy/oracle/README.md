# EduNex على Oracle Cloud Always Free

هذا الدليل يثبّت الموقع بشكل دائم (24/24) على سيرفر Oracle المجاني، برابط ثابت وHTTPS، دون reliance على حاسوبك.

## 1) إنشاء السيرفر
1. سجّل الدخول إلى Oracle Cloud → **Create a VM instance**.
2. اختر **Always Free** / `VM.Standard.A1.Flex` (ARM) أو أي خطة Always Free متاحة.
3. الصورة: **Ubuntu 22.04 / 24.04**.
4. في `VCN` → **Security Lists** → **Ingress Rules** أضف:
   - CIDR: `0.0.0.0/0` — Port `80` (TCP)
   - CIDR: `0.0.0.0/0` — Port `443` (TCP)
5. بعد الإنشاء، دوّن **Public IP**.

> ملاحظة: إذا تعذّر إنشاء ARM بسبب توفر السعة، جرّب منطقة أخرى أو خطة Always Free متاحة.

## 2) التثبيت بسطر واحد
اتصل بالسيرفر عبر SSH ثم نفّذ:

```bash
curl -fsSL https://raw.githubusercontent.com/yahyaooyahya999-wq/mathlibrary/main/deploy/oracle/setup.sh | sudo bash
```

أو إذا رفعت المجلد يدوياً:

```bash
sudo bash /opt/edunex/deploy/oracle/setup.sh
```

اختياري: لاستخدام نطاقك الخاص بدل `sslip.io`:

```bash
sudo bash /opt/edunex/deploy/oracle/setup.sh mon-domaine.com
```
(ويجب إضافة سجل `A` pointing إلى IP العام للسيرفر.)

## 3) ما الذي يفعله السكربت؟
- يثبّت Docker و Compose.
- يسحب الكود من GitHub إلى `/opt/edunex`.
- يولّد `deploy/oracle/.env` بمفاتيح عشوائية (لا تشاركه).
- يشغّل: `web` (Flask/Gunicorn) + `db` (PostgreSQL) + `caddy` (HTTPS تلقائي).
- يطبع لك في النهاية:
  - الرابط العام: `https://<ip-avec-tirets>.sslip.io`
  - كلمة مرور Admin
  - `SYNC_TOKEN`

## 4) ربط وكيل المزامنة من حاسوبك
عدّل `C:\Users\yahya\Documents\site web\sync\sync_config.json`:

```json
{
  "api_base": "https://الرابط-الذي-طبعه-السكربت",
  "token": "SYNC_TOKEN-من-السكربت",
  "library_root": "C:\\Users\\yahya\\Documents\\MathLibrary",
  "interval_seconds": 15,
  "max_file_mb": 60
}
```

ثم تحقق:

```bat
cd "C:\Users\yahya\Documents\site web"
py -3 -m sync.main check
```

## 5) أوامر مفيدة على السيرفر
```bash
cd /opt/edunex/deploy/oracle
docker compose logs -f web        # سجلات التطبيق
docker compose ps                 # حالة الحاويات
docker compose restart            # إعادة تشغيل
docker compose pull && docker compose up -d --build   # تحديث بعد git pull
```

## استكشاف الأخطاء
- إذا لم يفتح الرابط: تأكد من فتح المنفذين 80 و443 في Oracle Security List.
- إذا ظهرت شهادة غير مكتملة: انتظر دقيقة، Caddy يحصل على شهادة Let's Encrypt تلقائياً.
-iera إذا أردت رابطاً مDisplayName ثابتاً سهلاً: استخدم نطاقاً خاصاً مع سجل A بدل sslip.io.
