# Kuryerlik xizmatini boshqarish tizimi

Polvonova Dilnoza · 233-guruh · Loyiha boshqaruvi · 12-mavzu

Dispetcher buyurtma va manzilni kiritadi, faol kuryerni tanlaydi va jo‘natma yaratadi. Jo‘natmani kod yoki manzil orqali topish, yetkazish holatini yangilash va tarixini ko‘rish mumkin.

## Ishga tushirish

ZIP arxivni chiqaring va `kuryerlik-xizmati` papkasida quyidagi buyruqni bajaring.

```powershell
python app.py --open
```

Demo [mahalliy sahifada](http://127.0.0.1:8765/) ochiladi. Python 3.12 bilan sinovdan o‘tkazildi. Ishga tushirish uchun tashqi Python kutubxonalari kerak emas. Buyurtmalar va holatlar SQLite faylida saqlanadi. Birinchi ishga tushishda namunaviy ma’lumotlar qo‘shiladi.

## Namoyish

1. **Buyurtma qo‘shish** orqali qabul qiluvchi, jo‘natma nomi, og‘irlik va ikkala manzilni kiriting.
2. **Kuryer biriktirish** tugmasi orqali faol kuryerni tanlang. Tizim jo‘natma kodini beradi.
3. **Kuzatish** oynasida avval **Yo‘lda**, keyin **Yetkazildi** holatini saqlang.
4. **Jo‘natmalar** bo‘limida kod bilan qidiring. Yetkazish tarixi yozuvini oching.
5. **Kuryerlar** bo‘limida kuryer qo‘shing yoki band bo‘lmagan kuryer faolligini o‘zgartiring.

Og‘irlik oralig‘i 0,1–30 kg. Har bir buyurtmaga bitta jo‘natma yaratiladi. Manzilni yo‘lga chiqishdan oldin tahrirlash mumkin. Jo‘natma bekor qilinsa yoki yetkazilmasa sabab kiritiladi.

## Testlar

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

GitHub Actions shu testlarni push va pull request hodisalarida bajaradi. [Loyiha xartiyasi](docs/project-charter.md) qamrov, natijalar va mezonlarni belgilaydi.
