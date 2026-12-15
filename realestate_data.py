"""Sample real-estate business for the AI sales agent: one company, eight projects, policies and FAQs.

All of it is FICTIONAL demo data ("Raintor Properties" and its projects are made up; the areas are real and the
prices are set at realistic 2026 Dhaka / Cox's Bazar levels). Replace it with the business's own projects before
calling real customers. Each project is one document, written in Bangla and English. Every paragraph names its
project and stays under ~450 characters, so one search passage always carries the project name with the facts.
"""

BUSINESS = "raintor-properties"
COMPANY_BN = "রেইনটর প্রপার্টিজ"
COMPANY_EN = "Raintor Properties"

DOCUMENTS = [
    # ------------------------------------------------------------------ company
    ("Raintor Properties — company profile / কোম্পানি পরিচিতি", """
রেইনটর প্রপার্টিজ লিমিটেড একটি রিয়েল এস্টেট ডেভেলপার কোম্পানি, ২০১২ সাল থেকে কাজ করছে। আমরা জমির প্লট, ফ্ল্যাট, হোটেল শেয়ার, কমার্শিয়াল স্পেস আর ডুপ্লেক্স ভিলা বিক্রি করি। এখন পর্যন্ত ২৪টি প্রজেক্ট হস্তান্তর করা হয়েছে, ৩,৫০০+ পরিবার আমাদের গ্রাহক।

রেইনটর প্রপার্টিজের প্রধান অফিস: লেভেল ৭, রেইনটর টাওয়ার, গুলশান এভিনিউ, ঢাকা। অফিস খোলা শনিবার থেকে বৃহস্পতিবার সকাল ১০টা থেকে সন্ধ্যা ৭টা, শুক্রবার বিকেল ৩টা থেকে সন্ধ্যা ৭টা। হটলাইন ০৯৬১২-৩৪৫৬৭৮।

রেইনটর প্রপার্টিজের চলমান প্রজেক্ট: রেইনটর গ্রিন সিটি পূর্বাচল (জমির প্লট), রেইনটর লেক ভিউ রেসিডেন্স বসুন্ধরা (ফ্ল্যাট), রেইনটর হাইটস উত্তরা (ফ্ল্যাট), রেইনটর রেডি ফ্ল্যাট মোহাম্মদপুর (রেডি ফ্ল্যাট), রেইনটর সি পার্ল রিসোর্ট কক্সবাজার (হোটেল শেয়ার), রেইনটর কমার্শিয়াল পয়েন্ট মিরপুর ১০ (দোকান ও অফিস), রেইনটর ডুপ্লেক্স ভিলা গাজীপুর, রেইনটর রিভারসাইড সাভার (কম দামের প্লট)।

Raintor Properties Ltd. is a real estate developer working since 2012. We sell land plots, flats, hotel shares, commercial space and duplex villas. 24 projects handed over so far, 3,500+ families are our customers.

Raintor Properties head office: Level 7, Raintor Tower, Gulshan Avenue, Dhaka. Open Saturday to Thursday 10 AM to 7 PM, Friday 3 PM to 7 PM. Hotline 09612-345678.

Raintor Properties current projects: Raintor Green City Purbachal (land plots), Raintor Lake View Residence Bashundhara (flats), Raintor Heights Uttara (flats), Raintor Ready Flats Mohammadpur (ready flats), Raintor Sea Pearl Resort Cox's Bazar (hotel share), Raintor Commercial Point Mirpur 10 (shops and offices), Raintor Duplex Villa Gazipur, Raintor Riverside Savar (low-cost plots).
"""),

    # ------------------------------------------------------------------ 1. plots, Purbachal
    ("Raintor Green City, Purbachal — land plots / জমির প্লট", """
রেইনটর গ্রিন সিটি — পূর্বাচল ৩০০ ফিট রোডের পাশে, কাঞ্চন ব্রিজ থেকে ৫ মিনিট। গেটেড আবাসিক প্রজেক্ট, মোট ৬২০টি প্লট। প্লটের সাইজ ৩ কাঠা, ৫ কাঠা আর ১০ কাঠা।

রেইনটর গ্রিন সিটির দাম: ভেতরের প্লট প্রতি কাঠা ১২ লাখ টাকা। কর্নার প্লট প্রতি কাঠা ১৩ লাখ ২০ হাজার। মেইন রোড (৮০ ফিট রোড) সংলগ্ন প্লট প্রতি কাঠা ১৬ লাখ। উদাহরণ: ৩ কাঠা ভেতরের প্লট ৩৬ লাখ, ৫ কাঠা ৬০ লাখ।

রেইনটর গ্রিন সিটির পেমেন্ট: বুকিং মানি ২ লাখ টাকা। ডাউন পেমেন্ট ২০%। বাকি টাকা সর্বোচ্চ ৬০ মাসের কিস্তিতে; ৩৬ মাস পর্যন্ত কিস্তি সুদমুক্ত; ৪৮ মাসের কিস্তিতে বাকি টাকার ওপর মোট ৫% আর ৬০ মাসে মোট ৮% সার্ভিস চার্জ। উদাহরণ: ৩ কাঠা (৩৬ লাখ) — ডাউন পেমেন্ট ৭ লাখ ২০ হাজার, ৩৬ মাসে মাসিক কিস্তি ৮০ হাজার টাকা।

রেইনটর গ্রিন সিটির সুবিধা: ৪০ ফিট ও ৩০ ফিট ভেতরের রাস্তা, মসজিদ, স্কুলের জায়গা, ২টি পার্ক, লেক, কমিউনিটি সেন্টার, ২৪ ঘণ্টা সিকিউরিটি ও সিসিটিভি, বিদ্যুৎ ও পানির লাইন। ডেভেলপমেন্ট কাজ শেষ হবে জুন ২০২৮।

রেইনটর গ্রিন সিটির কাগজপত্র: জমির নামজারি ও খতিয়ান পরিষ্কার, লে-আউট প্ল্যান অনুমোদিত। পুরো টাকা পরিশোধের ৩০ দিনের মধ্যে রেজিস্ট্রি করে দেওয়া হয়; রেজিস্ট্রির সরকারি খরচ ক্রেতার।

রেইনটর গ্রিন সিটির অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): এককালীন পরিশোধে ৮% ছাড়। ৫০% ডাউন পেমেন্ট দিলে ৫% ছাড়। ১০ কাঠা প্লট নিলে রেজিস্ট্রেশনে ১ লাখ টাকা সহায়তা।

Raintor Green City — beside Purbachal 300 Feet Road, 5 minutes from Kanchan Bridge. Gated residential project with 620 plots. Plot sizes 3 katha, 5 katha and 10 katha.

Raintor Green City prices: inside plot Tk 12 lakh per katha. Corner plot Tk 13.2 lakh per katha. Main road (80 ft road) plot Tk 16 lakh per katha. Example: a 3 katha inside plot is Tk 36 lakh, 5 katha is Tk 60 lakh.

Raintor Green City payment: booking money Tk 2 lakh. Down payment 20%. The rest in up to 60 monthly installments; up to 36 months interest-free; a 48-month plan adds a 5% service charge on the remaining amount, a 60-month plan 8%. Example: 3 katha (Tk 36 lakh) — down payment Tk 7.2 lakh, 36 monthly installments of Tk 80,000.

Raintor Green City facilities: 40 ft and 30 ft internal roads, mosque, school land, 2 parks, a lake, community centre, 24-hour security and CCTV, electricity and water lines. Development work completes in June 2028.

Raintor Green City documents: land mutation and khatian clear, layout plan approved. Registration within 30 days of full payment; government registration costs are paid by the buyer.

Raintor Green City offers (until 31 December 2026): 8% discount on one-time payment. 5% discount with 50% down payment. Tk 1 lakh registration support on a 10 katha plot.
"""),

    # ------------------------------------------------------------------ 2. flats, Bashundhara
    ("Raintor Lake View Residence, Bashundhara — flats / ফ্ল্যাট", """
রেইনটর লেক ভিউ রেসিডেন্স — বসুন্ধরা আবাসিক এলাকা, ব্লক এল, লেকের পাশে। ১২ তলা ভবন, মোট ৪৪টি ফ্ল্যাট। ফ্ল্যাট সাইজ ১,৪৫০ বর্গফুট (৩ বেড, ৩ বাথ) আর ১,৮৫০ বর্গফুট (৩ বেড, ৪ বাথ, সার্ভেন্ট রুম)।

রেইনটর লেক ভিউ রেসিডেন্সের দাম: ১,৪৫০ বর্গফুট প্রতি বর্গফুট ১৫,৫০০ টাকা, মোট প্রায় ২ কোটি ২৫ লাখ। ১,৮৫০ বর্গফুট প্রতি বর্গফুট ১৬,০০০ টাকা, মোট ২ কোটি ৯৬ লাখ। কার পার্কিং ৮ লাখ টাকা আলাদা। লেক ভিউ ফ্লোরে (৬ তলার ওপরে) প্রতি বর্গফুট ৫০০ টাকা বেশি।

রেইনটর লেক ভিউ রেসিডেন্সের পেমেন্ট: বুকিং মানি ১০ লাখ। ডাউন পেমেন্ট ৩০%। বাকি টাকা হস্তান্তর পর্যন্ত ৩৬ মাসের কিস্তিতে। উদাহরণ: ১,৪৫০ বর্গফুট — ডাউন পেমেন্ট প্রায় ৬৭ লাখ ৪০ হাজার, মাসিক কিস্তি প্রায় ৪ লাখ ৩৭ হাজার। হস্তান্তর ডিসেম্বর ২০২৮।

রেইনটর লেক ভিউ রেসিডেন্সের সুবিধা: রুফটপ সুইমিং পুল, জিম, কমিউনিটি হল, ২টি লিফট, ১০০% জেনারেটর ব্যাকআপ, লেক ভিউ ব্যালকনি, ইন্টারকম, সিসিটিভি, ফায়ার সেফটি। স্কুল, হাসপাতাল ও শপিং মল ১০ মিনিটের মধ্যে। রাজউক অনুমোদিত নকশা।

রেইনটর লেক ভিউ রেসিডেন্সের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত বুকিং): কার পার্কিং ফ্রি (৮ লাখ টাকা সাশ্রয়)। এককালীন পরিশোধে আরও ৪% ছাড়।

Raintor Lake View Residence — Bashundhara Residential Area, Block L, beside the lake. 12-storey building, 44 flats. Flat sizes 1,450 sq ft (3 bed, 3 bath) and 1,850 sq ft (3 bed, 4 bath, servant room).

Raintor Lake View Residence prices: 1,450 sq ft at Tk 15,500 per sq ft, about Tk 2.25 crore total. 1,850 sq ft at Tk 16,000 per sq ft, Tk 2.96 crore total. Car parking Tk 8 lakh extra. Lake-view floors (above 6th floor) cost Tk 500 more per sq ft.

Raintor Lake View Residence payment: booking money Tk 10 lakh. Down payment 30%. The rest in 36 monthly installments until handover. Example: 1,450 sq ft — down payment about Tk 67.4 lakh, monthly installment about Tk 4.37 lakh. Handover December 2028.

Raintor Lake View Residence facilities: rooftop swimming pool, gym, community hall, 2 lifts, 100% generator backup, lake-view balcony, intercom, CCTV, fire safety. School, hospital and shopping mall within 10 minutes. RAJUK-approved design.

Raintor Lake View Residence offers (bookings until 31 December 2026): free car parking (saves Tk 8 lakh). A further 4% discount on one-time payment.
"""),

    # ------------------------------------------------------------------ 3. flats, Uttara
    ("Raintor Heights, Uttara — flats / ফ্ল্যাট", """
রেইনটর হাইটস — উত্তরা সেক্টর ১৫, দিয়াবাড়ি মেট্রো স্টেশন থেকে হেঁটে ৫ মিনিট। ১০ তলা ভবন, ৩৬টি ফ্ল্যাট। ফ্ল্যাট সাইজ ১,০৫০ বর্গফুট (৩ বেড, ২ বাথ) আর ১,২৫০ বর্গফুট (৩ বেড, ৩ বাথ)। মধ্যবিত্ত পরিবারের জন্য উপযুক্ত।

রেইনটর হাইটসের দাম: প্রতি বর্গফুট ৯,৮০০ টাকা। ১,০৫০ বর্গফুট মোট ১ কোটি ২ লাখ ৯০ হাজার। ১,২৫০ বর্গফুট মোট ১ কোটি ২২ লাখ ৫০ হাজার। কার পার্কিং ৫ লাখ টাকা।

রেইনটর হাইটসের পেমেন্ট: বুকিং মানি ৫ লাখ। ডাউন পেমেন্ট ২৫%। বাকি টাকা ৪৮ মাসের কিস্তিতে। উদাহরণ: ১,০৫০ বর্গফুট — ডাউন পেমেন্ট প্রায় ২৫ লাখ ৭২ হাজার, মাসিক কিস্তি প্রায় ১ লাখ ৬১ হাজার। হস্তান্তর জুন ২০২৮। পার্টনার ব্যাংক থেকে ৭০% পর্যন্ত হোম লোনের সুবিধা।

রেইনটর হাইটসের সুবিধা: মেট্রো রেলের কাছে, ১টি লিফট, জেনারেটর, ছাদ বাগান, শিশুদের খেলার জায়গা, সিকিউরিটি। স্কুল, কলেজ ও হাসপাতাল কাছে। রাজউক অনুমোদিত নকশা।

রেইনটর হাইটসের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): ফ্রি কিচেন কেবিনেট। এককালীন পরিশোধে ৩% ছাড়।

Raintor Heights — Uttara Sector 15, a 5-minute walk from Diabari metro station. 10-storey building, 36 flats. Flat sizes 1,050 sq ft (3 bed, 2 bath) and 1,250 sq ft (3 bed, 3 bath). Suited to middle-income families.

Raintor Heights prices: Tk 9,800 per sq ft. 1,050 sq ft totals Tk 1.029 crore. 1,250 sq ft totals Tk 1.225 crore. Car parking Tk 5 lakh.

Raintor Heights payment: booking money Tk 5 lakh. Down payment 25%. The rest in 48 monthly installments. Example: 1,050 sq ft — down payment about Tk 25.72 lakh, monthly installment about Tk 1.61 lakh. Handover June 2028. Home loans up to 70% from partner banks.

Raintor Heights facilities: close to the metro, 1 lift, generator, rooftop garden, children's play area, security. Schools, colleges and a hospital nearby. RAJUK-approved design.

Raintor Heights offers (until 31 December 2026): free kitchen cabinets. 3% discount on one-time payment.
"""),

    # ------------------------------------------------------------------ 4. ready flats, Mohammadpur
    ("Raintor Ready Flats, Mohammadpur — ready to move / রেডি ফ্ল্যাট", """
রেইনটর রেডি ফ্ল্যাট — মোহাম্মদপুর, তাজমহল রোডের কাছে। রেডি ফ্ল্যাট, এখনই ওঠা যাবে। ফ্ল্যাট সাইজ ১,২০০ বর্গফুট, ৩ বেড, ৩ বাথ, ২ ব্যালকনি। মাত্র ৬টি ফ্ল্যাট বাকি আছে।

রেইনটর রেডি ফ্ল্যাটের দাম: প্রতিটি ফ্ল্যাট ১ কোটি ২৫ লাখ টাকা (প্রতি বর্গফুট প্রায় ১০,৪০০), কার পার্কিংসহ।

রেইনটর রেডি ফ্ল্যাটের পেমেন্ট: বুকিং মানি ৫ লাখ। ৪০% ডাউন পেমেন্ট, বাকি টাকা ১২ মাসের মধ্যে। পার্টনার ব্যাংক থেকে ৭০% পর্যন্ত হোম লোন। পুরো টাকা দিলেই সাথে সাথে চাবি ও রেজিস্ট্রি।

রেইনটর রেডি ফ্ল্যাটের সুবিধা: সাথে সাথে বসবাস বা ভাড়া দেওয়া যায়; এই এলাকায় ১,২০০ বর্গফুট ফ্ল্যাটের ভাড়া মাসে প্রায় ২৮-৩২ হাজার টাকা। লিফট, জেনারেটর, গ্যাস সংযোগ, সিকিউরিটি।

রেইনটর রেডি ফ্ল্যাটের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): এই মাসে বুকিং দিলে ২ লাখ টাকা ছাড়।

Raintor Ready Flats — Mohammadpur, near Tajmahal Road. Ready flats, move in now. Flat size 1,200 sq ft, 3 bed, 3 bath, 2 balconies. Only 6 flats left.

Raintor Ready Flats price: Tk 1.25 crore per flat (about Tk 10,400 per sq ft), car parking included.

Raintor Ready Flats payment: booking money Tk 5 lakh. 40% down payment, the rest within 12 months. Home loans up to 70% from partner banks. Keys and registration immediately after full payment.

Raintor Ready Flats benefits: live in or rent out right away; a 1,200 sq ft flat in this area rents for about Tk 28,000-32,000 a month. Lift, generator, gas connection, security.

Raintor Ready Flats offer (until 31 December 2026): Tk 2 lakh discount for booking this month.
"""),

    # ------------------------------------------------------------------ 5. hotel share, Cox's Bazar
    ("Raintor Sea Pearl Resort, Cox's Bazar — hotel share / হোটেল শেয়ার", """
রেইনটর সি পার্ল রিসোর্ট — কক্সবাজার, ইনানী মেরিন ড্রাইভ, সমুদ্রের সামনে। ২২০ রুমের ফাইভ স্টার মানের রিসোর্ট, পুল, স্পা, কনভেনশন হল। হোটেল চালু হবে ডিসেম্বর ২০২৭। এখানে হোটেল শেয়ার বা পুরো রুম কেনা যায়।

রেইনটর সি পার্ল রিসোর্টের শেয়ারের দাম: ১টি শেয়ার ৮ লাখ টাকা। ৩টি শেয়ারের প্যাকেজ ২২ লাখ ৫০ হাজার। পুরো একটি রুমের মালিকানা (৩৭৫ বর্গফুট, সি ভিউ) ৩০ লাখ টাকা। রুমের মালিকানায় রুমের অংশের রেজিস্টার্ড দলিল দেওয়া হয়।

রেইনটর সি পার্ল রিসোর্টের পেমেন্ট: বুকিং মানি ১ লাখ। বাকি টাকা ২৪ মাসের কিস্তিতে, সুদমুক্ত। উদাহরণ: ১টি শেয়ার — বুকিংয়ের পর মাসিক কিস্তি প্রায় ২৯ হাজার টাকা।

রেইনটর সি পার্ল রিসোর্টের সুবিধা: হোটেল চালু হওয়ার পর হোটেলের লাভ থেকে বছরে দুইবার মুনাফা; প্রত্যাশিত বার্ষিক রিটার্ন ১২-১৫%, তবে এটি নিশ্চিত নয়, হোটেলের ব্যবসার ওপর নির্ভর করে। প্রতি শেয়ারে বছরে ৭ রাত ফ্রি থাকা। রেস্টুরেন্টে ৩০% ছাড়। শেয়ার বিক্রি বা হস্তান্তর করা যায়।

রেইনটর সি পার্ল রিসোর্টের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): আর্লি বার্ড ৫% ছাড়, আর প্রথম বছরে ১ রাত অতিরিক্ত ফ্রি থাকা।

Raintor Sea Pearl Resort — Cox's Bazar, Inani Marine Drive, sea-facing. A 220-room five-star-standard resort with pool, spa and convention hall. The hotel opens in December 2027. You can buy hotel shares or a whole room.

Raintor Sea Pearl Resort share prices: 1 share Tk 8 lakh. A 3-share package Tk 22.5 lakh. Full ownership of one room (375 sq ft, sea view) Tk 30 lakh. Room owners get a registered deed for their room portion.

Raintor Sea Pearl Resort payment: booking money Tk 1 lakh. The rest in 24 interest-free monthly installments. Example: 1 share — about Tk 29,000 a month after booking.

Raintor Sea Pearl Resort benefits: after opening, profit from the hotel is paid twice a year; expected annual return 12-15%, but it is not guaranteed and depends on the hotel's business. 7 free nights a year per share. 30% off at the restaurant. Shares can be sold or transferred.

Raintor Sea Pearl Resort offer (until 31 December 2026): early-bird 5% discount, plus 1 extra free night in the first year.
"""),

    # ------------------------------------------------------------------ 6. commercial, Mirpur
    ("Raintor Commercial Point, Mirpur 10 — shops and offices / দোকান ও অফিস", """
রেইনটর কমার্শিয়াল পয়েন্ট — মিরপুর ১০ গোলচত্বর, মেট্রো স্টেশনের পাশে। ১৪ তলা কমার্শিয়াল ভবন। নিচের ৩ তলায় দোকান (১৫০ থেকে ৩০০ বর্গফুট), ওপরের তলায় অফিস স্পেস (১,০০০ বর্গফুট থেকে)।

রেইনটর কমার্শিয়াল পয়েন্টের দাম: গ্রাউন্ড ফ্লোরের দোকান প্রতি বর্গফুট ৩২,০০০ টাকা (২০০ বর্গফুট দোকান ৬৪ লাখ)। ১ম ও ২য় তলার দোকান প্রতি বর্গফুট ২৪,০০০। অফিস স্পেস প্রতি বর্গফুট ১৪,৫০০ (১,০০০ বর্গফুট ১ কোটি ৪৫ লাখ)।

রেইনটর কমার্শিয়াল পয়েন্টের পেমেন্ট: বুকিং মানি ৩ লাখ। ডাউন পেমেন্ট ৩০%, বাকি ৩৬ মাসের কিস্তিতে। হস্তান্তর ডিসেম্বর ২০২৭।

রেইনটর কমার্শিয়াল পয়েন্টের সুবিধা: প্রচুর মানুষের চলাচল, মেট্রোর পাশে; প্রত্যাশিত ভাড়া আয় বছরে দামের ৬-৮% (নিশ্চিত নয়)। ৪টি লিফট, এস্কেলেটর, সেন্ট্রাল এসি, পার্কিং, ফায়ার সেফটি।

রেইনটর কমার্শিয়াল পয়েন্টের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): এককালীন পরিশোধে ৬% ছাড়।

Raintor Commercial Point — Mirpur 10 roundabout, beside the metro station. 14-storey commercial building. Shops on the lower 3 floors (150 to 300 sq ft), office space on the upper floors (from 1,000 sq ft).

Raintor Commercial Point prices: ground-floor shops Tk 32,000 per sq ft (a 200 sq ft shop is Tk 64 lakh). 1st and 2nd floor shops Tk 24,000 per sq ft. Office space Tk 14,500 per sq ft (1,000 sq ft is Tk 1.45 crore).

Raintor Commercial Point payment: booking money Tk 3 lakh. Down payment 30%, the rest in 36 monthly installments. Handover December 2027.

Raintor Commercial Point benefits: heavy footfall beside the metro; expected rental income 6-8% of the price a year (not guaranteed). 4 lifts, escalator, central AC, parking, fire safety.

Raintor Commercial Point offer (until 31 December 2026): 6% discount on one-time payment.
"""),

    # ------------------------------------------------------------------ 7. duplex villa, Gazipur
    ("Raintor Duplex Villa, Gazipur — duplex villa and plots / ডুপ্লেক্স ভিলা", """
রেইনটর ডুপ্লেক্স ভিলা — গাজীপুর, রাজেন্দ্রপুর, ভাওয়াল জাতীয় উদ্যানের কাছে, ঢাকা-ময়মনসিংহ হাইওয়ে থেকে ১০ মিনিট। সবুজ পরিবেশে ৮০টি ডুপ্লেক্স ভিলা। ৫ কাঠা জমির ওপর ২,৪০০ বর্গফুটের দোতলা বাড়ি, ৪ বেড, বাগান ও গাড়ি রাখার জায়গা।

রেইনটর ডুপ্লেক্স ভিলার দাম: জমিসহ তৈরি ডুপ্লেক্স ভিলা ১ কোটি ৬৫ লাখ টাকা। শুধু ৫ কাঠার প্লট নিতে চাইলে ৪৫ লাখ টাকা (প্রতি কাঠা ৯ লাখ)।

রেইনটর ডুপ্লেক্স ভিলার পেমেন্ট: বুকিং মানি ৫ লাখ। ডাউন পেমেন্ট ২০%, বাকি সর্বোচ্চ ৬০ মাসের কিস্তিতে; ৩৬ মাস পর্যন্ত সুদমুক্ত, ৪৮ মাসে মোট ৪% আর ৬০ মাসে মোট ৬% সার্ভিস চার্জ। ভিলা হস্তান্তর মার্চ ২০২৯।

রেইনটর ডুপ্লেক্স ভিলার সুবিধা: গেটেড কমিউনিটি, ক্লাবহাউস, সুইমিং পুল, জগিং ট্র্যাক, সিকিউরিটি। উইকেন্ড হোম বা অবসরের পর থাকার জন্য উপযুক্ত।

রেইনটর ডুপ্লেক্স ভিলার অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): ফ্রি ল্যান্ডস্কেপিং ও বাগান তৈরি। এককালীন পরিশোধে ৫% ছাড়।

Raintor Duplex Villa — Gazipur, Rajendrapur, near Bhawal National Park, 10 minutes from the Dhaka-Mymensingh highway. 80 duplex villas in a green setting. A 2,400 sq ft two-storey house on 5 katha of land, 4 bed, garden and parking.

Raintor Duplex Villa prices: finished duplex villa with land Tk 1.65 crore. A 5 katha plot only Tk 45 lakh (Tk 9 lakh per katha).

Raintor Duplex Villa payment: booking money Tk 5 lakh. Down payment 20%, the rest in up to 60 monthly installments; interest-free up to 36 months, a 48-month plan adds 4% and a 60-month plan 6% service charge. Villa handover March 2029.

Raintor Duplex Villa benefits: gated community, clubhouse, swimming pool, jogging track, security. Good as a weekend home or for retirement.

Raintor Duplex Villa offers (until 31 December 2026): free landscaping and garden. 5% discount on one-time payment.
"""),

    # ------------------------------------------------------------------ 8. low-cost plots, Savar
    ("Raintor Riverside, Savar — low-cost plots / কম দামের প্লট", """
রেইনটর রিভারসাইড — সাভার, বংশী নদীর পাশে, ঢাকা-আরিচা হাইওয়ে থেকে ৭ মিনিট। কম দামে জমি কেনার প্রজেক্ট, ৪৫০টি প্লট। প্লটের সাইজ ৩ কাঠা আর ৫ কাঠা।

রেইনটর রিভারসাইডের দাম: প্রতি কাঠা ৬ লাখ ৫০ হাজার টাকা। ৩ কাঠার প্লট ১৯ লাখ ৫০ হাজার, ৫ কাঠার প্লট ৩২ লাখ ৫০ হাজার। নদীর দিকের প্লট প্রতি কাঠা ৭ লাখ ৫০ হাজার।

রেইনটর রিভারসাইডের পেমেন্ট: বুকিং মানি মাত্র ৫০ হাজার টাকা। ডাউন পেমেন্ট ১৫%। বাকি টাকা সর্বোচ্চ ৭২ মাসের কিস্তিতে। উদাহরণ: ৩ কাঠা — ডাউন পেমেন্ট প্রায় ২ লাখ ৯২ হাজার, ৭২ মাসে মাসিক কিস্তি প্রায় ২৩ হাজার টাকা।

রেইনটর রিভারসাইডের সুবিধা: ২৫ ফিট রাস্তা, মসজিদ, খেলার মাঠ, নদীর পাড়ে ওয়াকওয়ে, সিকিউরিটি। জমির দাম প্রতি বছর বাড়ছে, বিনিয়োগের জন্য ভালো।

রেইনটর রিভারসাইডের অফার (৩১ ডিসেম্বর ২০২৬ পর্যন্ত): এককালীন পরিশোধে ১০% ছাড়।

Raintor Riverside — Savar, beside the Bangshi river, 7 minutes from the Dhaka-Aricha highway. A low-cost land project with 450 plots. Plot sizes 3 katha and 5 katha.

Raintor Riverside prices: Tk 6.5 lakh per katha. A 3 katha plot is Tk 19.5 lakh, a 5 katha plot Tk 32.5 lakh. River-side plots Tk 7.5 lakh per katha.

Raintor Riverside payment: booking money only Tk 50,000. Down payment 15%. The rest in up to 72 monthly installments. Example: 3 katha — down payment about Tk 2.92 lakh, about Tk 23,000 a month for 72 months.

Raintor Riverside benefits: 25 ft roads, mosque, playground, riverside walkway, security. Land prices rise every year, a good investment.

Raintor Riverside offer (until 31 December 2026): 10% discount on one-time payment.
"""),

    # ------------------------------------------------------------------ policies
    ("Raintor Properties — payment, installments and refund policy / পেমেন্ট ও কিস্তির নিয়ম", """
রেইনটর প্রপার্টিজে পেমেন্টের মাধ্যম: ব্যাংক ট্রান্সফার, চেক, পে-অর্ডার। বুকিং মানি ১ লাখ টাকা পর্যন্ত বিকাশ বা নগদে দেওয়া যায়। সব পেমেন্টের মানি রিসিট দেওয়া হয়।

রেইনটর প্রপার্টিজে কিস্তির নিয়ম: প্রতি মাসের ১০ তারিখের মধ্যে কিস্তি দিতে হয়। দেরি হলে ১৫ দিন পর বকেয়া টাকার ওপর মাসে ১% লেট ফি। পরপর ৬টি কিস্তি না দিলে বরাদ্দ বাতিল হতে পারে। চাইলে আগেভাগে সব টাকা দিয়ে দেওয়া যায়।

রেইনটর প্রপার্টিজে বুকিং বাতিল ও টাকা ফেরত: বুকিংয়ের ৯০ দিনের মধ্যে বাতিল করলে মোট জমা টাকার ১০% কেটে বাকি টাকা ৬০ দিনের মধ্যে ফেরত। ৯০ দিনের পর বাতিল করলে ২০% কাটা হয়।

রেইনটর প্রপার্টিজে হস্তান্তর ও নাম পরিবর্তন: পুরো টাকা দেওয়ার আগে অন্য কারও নামে ট্রান্সফার করা যায়, ট্রান্সফার ফি ২%।

Raintor Properties payment methods: bank transfer, cheque, pay order. Booking money up to Tk 1 lakh can be paid by bKash or Nagad. A money receipt is given for every payment.

Raintor Properties installment rules: installments are due by the 10th of each month. After 15 days late, a 1% monthly late fee on the overdue amount. Missing 6 installments in a row may cancel the allotment. Early full payment is allowed.

Raintor Properties cancellation and refund: cancel within 90 days of booking and 10% of the total paid is deducted, the rest refunded within 60 days. After 90 days, 20% is deducted.

Raintor Properties transfer and name change: before full payment the allotment can be transferred to another person, transfer fee 2%.
"""),

    ("Raintor Properties — buying process, documents and costs / কেনার নিয়ম ও কাগজপত্র", """
রেইনটর প্রপার্টিজে কেনার ধাপ: ১) প্রজেক্ট দেখা বা সাইট ভিজিট, ২) প্লট বা ফ্ল্যাট পছন্দ, ৩) বুকিং মানি দিয়ে বুকিং, ৪) ৩০ দিনের মধ্যে ডাউন পেমেন্ট ও চুক্তি সই, ৫) কিস্তি, ৬) পুরো টাকা পরিশোধের পর রেজিস্ট্রি ও হস্তান্তর।

রেইনটর প্রপার্টিজে বুকিংয়ের কাগজ: জাতীয় পরিচয়পত্র (এনআইডি), ২ কপি ছবি, টিআইএন সার্টিফিকেট, নমিনির এনআইডি ও ছবি।

রেইনটর প্রপার্টিজে রেজিস্ট্রি খরচ: রেজিস্ট্রির সরকারি খরচ (স্ট্যাম্প, রেজিস্ট্রেশন ফি, কর) ক্রেতা দেন, সাধারণত দলিল মূল্যের প্রায় ৮-১০%, সরকারি নিয়মে পরিবর্তন হতে পারে। আমাদের টিম রেজিস্ট্রির সব কাজে সাহায্য করে।

রেইনটর প্রপার্টিজে হোম লোন: ফ্ল্যাটের জন্য পার্টনার ব্যাংক থেকে দামের ৭০% পর্যন্ত লোন, সর্বোচ্চ ২০ বছর। লোনের কাগজপত্রে আমাদের টিম সাহায্য করে।

Raintor Properties buying steps: 1) see the project or visit the site, 2) choose a plot or flat, 3) book with the booking money, 4) down payment and agreement within 30 days, 5) installments, 6) registration and handover after full payment.

Raintor Properties booking documents: national ID (NID), 2 photos, TIN certificate, nominee's NID and photo.

Raintor Properties registration costs: the buyer pays government registration costs (stamp, registration fee, taxes), usually about 8-10% of the deed value, subject to government rules. Our team helps with all registration work.

Raintor Properties home loans: up to 70% of a flat's price from partner banks, up to 20 years. Our team helps with the loan papers.
"""),

    ("Raintor Properties — site visit and NRB support / সাইট ভিজিট ও প্রবাসী সেবা", """
রেইনটর প্রপার্টিজে সাইট ভিজিট: প্রতি শুক্রবার ও শনিবার সকাল ১০টায় গুলশান অফিস থেকে ফ্রি গাড়িতে প্রজেক্ট দেখাতে নেওয়া হয়। অন্য দিনেও আগে জানালে ব্যবস্থা করা যায়। সাইট ভিজিটে কোনো খরচ নেই, কোনো বাধ্যবাধকতাও নেই।

রেইনটর প্রপার্টিজে প্রবাসী (এনআরবি) গ্রাহকদের জন্য: বিদেশ থেকে ব্যাংকের মাধ্যমে টাকা পাঠানো যায়। ভিডিও কলে প্রজেক্ট দেখানো হয়। পাওয়ার অব অ্যাটর্নির মাধ্যমে দেশে থাকা আত্মীয় রেজিস্ট্রি করতে পারেন। প্রবাসীদের জন্য ১% অতিরিক্ত ছাড়।

Raintor Properties site visits: every Friday and Saturday at 10 AM a free car takes customers from the Gulshan office to see the projects. Other days can be arranged with notice. Site visits are free and carry no obligation.

Raintor Properties for overseas (NRB) customers: send money from abroad through a bank. Video-call project tours. A relative in Bangladesh can register through a power of attorney. An extra 1% discount for NRB customers.
"""),

    ("Raintor Properties — all current offers / চলমান সব অফার", """
রেইনটর প্রপার্টিজের ডিসেম্বর ২০২৬ অফার (৩১ ডিসেম্বর পর্যন্ত): গ্রিন সিটি পূর্বাচল প্লটে এককালীন ৮% ছাড়; লেক ভিউ বসুন্ধরায় ফ্রি কার পার্কিং; হাইটস উত্তরায় ফ্রি কিচেন কেবিনেট; রেডি ফ্ল্যাট মোহাম্মদপুরে ২ লাখ ছাড়।

রেইনটর প্রপার্টিজের আরও অফার: সি পার্ল রিসোর্ট কক্সবাজারে আর্লি বার্ড ৫% ছাড়; কমার্শিয়াল পয়েন্ট মিরপুরে এককালীন ৬% ছাড়; ডুপ্লেক্স ভিলা গাজীপুরে ফ্রি ল্যান্ডস্কেপিং; রিভারসাইড সাভারে এককালীন ১০% ছাড়। প্রবাসীদের জন্য সব প্রজেক্টে ১% অতিরিক্ত ছাড়।

Raintor Properties December 2026 offers (until 31 December): Green City Purbachal plots 8% off one-time payment; Lake View Bashundhara free car parking; Heights Uttara free kitchen cabinets; Ready Flats Mohammadpur Tk 2 lakh off.

More Raintor Properties offers: Sea Pearl Resort Cox's Bazar early-bird 5% off; Commercial Point Mirpur 6% off one-time payment; Duplex Villa Gazipur free landscaping; Riverside Savar 10% off one-time payment. NRB customers get an extra 1% on every project.
"""),
]


# ---------------------------------------------------------------------------
# Full payment plans: every size of every project, every installment term. Figures are calculated here, so the
# agent never has to do sums on a call. Booking money is part of the down payment.
# ---------------------------------------------------------------------------

L, CR = 100_000, 10_000_000

PLANS = [
    {"en": "Raintor Green City", "bn": "রেইনটর গ্রিন সিটি", "booking": 2 * L, "down_pct": 20,
     "terms": {12: 0, 24: 0, 36: 0, 48: 5, 60: 8}, "one_time_pct": 8,
     "units": [("3 katha inside plot", "৩ কাঠা ভেতরের প্লট", 36 * L), ("5 katha inside plot", "৫ কাঠা ভেতরের প্লট", 60 * L),
               ("10 katha inside plot", "১০ কাঠা ভেতরের প্লট", 120 * L), ("3 katha corner plot", "৩ কাঠা কর্নার প্লট", 39.6 * L),
               ("5 katha corner plot", "৫ কাঠা কর্নার প্লট", 66 * L), ("3 katha main-road plot", "৩ কাঠা মেইন রোডের প্লট", 48 * L),
               ("5 katha main-road plot", "৫ কাঠা মেইন রোডের প্লট", 80 * L)]},
    {"en": "Raintor Lake View Residence", "bn": "রেইনটর লেক ভিউ রেসিডেন্স", "booking": 10 * L, "down_pct": 30,
     "terms": {24: 0, 36: 0}, "one_time_pct": 4,
     "extra_en": "Car parking Tk 8 lakh extra, free for bookings until 31 December 2026.",
     "extra_bn": "কার পার্কিং ৮ লাখ টাকা আলাদা, ৩১ ডিসেম্বর ২০২৬ পর্যন্ত বুকিংয়ে ফ্রি।",
     "units": [("1,450 sq ft flat", "১,৪৫০ বর্গফুট ফ্ল্যাট", 1450 * 15500),
               ("1,450 sq ft flat, lake-view floor", "১,৪৫০ বর্গফুট ফ্ল্যাট, লেক ভিউ ফ্লোর", 1450 * 16000),
               ("1,850 sq ft flat", "১,৮৫০ বর্গফুট ফ্ল্যাট", 1850 * 16000),
               ("1,850 sq ft flat, lake-view floor", "১,৮৫০ বর্গফুট ফ্ল্যাট, লেক ভিউ ফ্লোর", 1850 * 16500)]},
    {"en": "Raintor Heights", "bn": "রেইনটর হাইটস", "booking": 5 * L, "down_pct": 25,
     "terms": {24: 0, 36: 0, 48: 0}, "one_time_pct": 3,
     "extra_en": "Car parking Tk 5 lakh extra.", "extra_bn": "কার পার্কিং ৫ লাখ টাকা আলাদা।",
     "units": [("1,050 sq ft flat", "১,০৫০ বর্গফুট ফ্ল্যাট", 1050 * 9800), ("1,250 sq ft flat", "১,২৫০ বর্গফুট ফ্ল্যাট", 1250 * 9800)]},
    {"en": "Raintor Ready Flats", "bn": "রেইনটর রেডি ফ্ল্যাট", "booking": 5 * L, "down_pct": 40,
     "terms": {6: 0, 12: 0}, "one_time_pct": 0,
     "extra_en": "Tk 2 lakh off for booking this month (until 31 December 2026): the flat is then Tk 1 crore 23 lakh.",
     "extra_bn": "এই মাসে (৩১ ডিসেম্বর ২০২৬ পর্যন্ত) বুকিংয়ে ২ লাখ টাকা ছাড়, তখন দাম ১ কোটি ২৩ লাখ।",
     "units": [("1,200 sq ft ready flat with parking", "১,২০০ বর্গফুট রেডি ফ্ল্যাট, পার্কিংসহ", 125 * L)]},
    {"en": "Raintor Sea Pearl Resort", "bn": "রেইনটর সি পার্ল রিসোর্ট", "booking": 1 * L, "down_pct": 0,
     "terms": {12: 0, 24: 0}, "one_time_pct": 5,
     "extra_en": "Expected return 12-15% a year after the hotel opens; not guaranteed.",
     "extra_bn": "হোটেল চালুর পর প্রত্যাশিত বার্ষিক রিটার্ন ১২-১৫%, নিশ্চিত নয়।",
     "units": [("1 hotel share", "১টি হোটেল শেয়ার", 8 * L), ("3-share package", "৩ শেয়ারের প্যাকেজ", 22.5 * L),
               ("1 full sea-view room (375 sq ft)", "পুরো ১টি সি ভিউ রুম (৩৭৫ বর্গফুট)", 30 * L)]},
    {"en": "Raintor Commercial Point", "bn": "রেইনটর কমার্শিয়াল পয়েন্ট", "booking": 3 * L, "down_pct": 30,
     "terms": {24: 0, 36: 0}, "one_time_pct": 6,
     "units": [("150 sq ft ground-floor shop", "১৫০ বর্গফুট গ্রাউন্ড ফ্লোর দোকান", 150 * 32000),
               ("200 sq ft ground-floor shop", "২০০ বর্গফুট গ্রাউন্ড ফ্লোর দোকান", 200 * 32000),
               ("300 sq ft ground-floor shop", "৩০০ বর্গফুট গ্রাউন্ড ফ্লোর দোকান", 300 * 32000),
               ("200 sq ft shop, 1st/2nd floor", "২০০ বর্গফুট দোকান, ১ম বা ২য় তলা", 200 * 24000),
               ("1,000 sq ft office", "১,০০০ বর্গফুট অফিস", 1000 * 14500), ("1,500 sq ft office", "১,৫০০ বর্গফুট অফিস", 1500 * 14500)]},
    {"en": "Raintor Duplex Villa", "bn": "রেইনটর ডুপ্লেক্স ভিলা", "booking": 5 * L, "down_pct": 20,
     "terms": {24: 0, 36: 0, 48: 4, 60: 6}, "one_time_pct": 5,
     "units": [("Duplex villa with 5 katha land", "৫ কাঠা জমিসহ ডুপ্লেক্স ভিলা", 165 * L),
               ("5 katha plot only", "শুধু ৫ কাঠার প্লট", 45 * L)]},
    {"en": "Raintor Riverside", "bn": "রেইনটর রিভারসাইড", "booking": 50_000, "down_pct": 15,
     "terms": {24: 0, 36: 0, 48: 0, 72: 0}, "one_time_pct": 10,
     "units": [("3 katha plot", "৩ কাঠার প্লট", 19.5 * L), ("5 katha plot", "৫ কাঠার প্লট", 32.5 * L),
               ("3 katha river-side plot", "৩ কাঠা নদীর দিকের প্লট", 22.5 * L),
               ("5 katha river-side plot", "৫ কাঠা নদীর দিকের প্লট", 37.5 * L)]},
]

_BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")


def _words(amount: float, bn: bool) -> str:
    """36,00,000 → '৩৬ লাখ' / '36 lakh'; 1,22,50,000 → '১ কোটি ২২ লাখ ৫০ হাজার'."""
    n = int(round(amount))
    crore, rest = divmod(n, CR)
    lakh, rest = divmod(rest, L)
    thousand = round(rest / 1000)
    if thousand == 100:
        lakh, thousand = lakh + 1, 0
    parts = []
    for value, word_bn, word_en in ((crore, "কোটি", "crore"), (lakh, "লাখ", "lakh"), (thousand, "হাজার", "thousand")):
        if value:
            parts.append(f"{value} {word_bn if bn else word_en}")
    text = " ".join(parts) or "0"
    return text.translate(_BN) + " টাকা" if bn else "Tk " + text


def plan_rows(plan: dict) -> list[dict]:
    """Every unit of a project with down payment, the rest and the monthly installment for each term."""
    rows = []
    for en, bn, price in plan["units"]:
        down = max(plan["booking"], price * plan["down_pct"] / 100)
        rest = price - down
        monthly = {m: round(rest * (1 + pct / 100) / m / 100) * 100 for m, pct in plan["terms"].items()}
        one_time = price * (1 - plan["one_time_pct"] / 100) if plan["one_time_pct"] else None
        totals = {m: down + rest * (1 + pct / 100) for m, pct in plan["terms"].items()}
        rows.append({"en": en, "bn": bn, "price": price, "down": down, "rest": rest, "monthly": monthly,
                     "totals": totals, "one_time": one_time})
    return rows


def _pct(x) -> str:
    x = float(x or 0)
    return str(int(x)) if x == int(x) else f"{x:g}"


def plan_document(plan: dict) -> tuple[str, str]:
    """One project's full payment plan in Bangla and English: every unit, every installment term."""
    if True:
        paras = []
        for r in plan_rows(plan):
            terms_bn = "; ".join(
                f"{m} মাসে মাসিক {_words(v, True)}" + (f" ({_pct(plan['terms'][m])}% সার্ভিস চার্জসহ)" if plan['terms'][m] else "")
                for m, v in r["monthly"].items()).translate(_BN)
            down_bn = (f"বুকিং মানি {_words(plan['booking'], True)}, ডাউন পেমেন্ট (বুকিংসহ) {_words(r['down'], True)}"
                       if plan["down_pct"] else f"বুকিং মানি {_words(plan['booking'], True)}")
            one_bn = (f" এককালীন পরিশোধে {_pct(plan['one_time_pct'])}% ছাড়ে {_words(r['one_time'], True)}।".translate(_BN)
                      if r["one_time"] else "")
            charged = [m for m, pct in plan["terms"].items() if pct]
            total_bn = (" কিস্তিতে মোট পরিশোধ: " + "; ".join(
                f"{m} মাসে {_words(r['totals'][m], True)}" for m in charged).translate(_BN) + "; বাকি মেয়াদে মোট দাম একই।"
                if charged else " সব কিস্তি সুদমুক্ত, কিস্তিতে নিলেও মোট দাম একই।")
            paras.append(f"{plan['bn']} — {r['bn']}: মোট দাম {_words(r['price'], True)}। {down_bn}, বাকি "
                         f"{_words(r['rest'], True)}। কিস্তি: {terms_bn}।")
            paras.append(f"{plan['bn']} — {r['bn']} (মোট দাম {_words(r['price'], True)}):{total_bn}{one_bn}")
        for r in plan_rows(plan):
            terms_en = "; ".join(
                f"{m} months: {_words(v, False)} a month" + (f" (incl. {_pct(plan['terms'][m])}% service charge)" if plan['terms'][m] else "")
                for m, v in r["monthly"].items())
            down_en = (f"booking money {_words(plan['booking'], False)}, down payment incl. booking {_words(r['down'], False)}"
                       if plan["down_pct"] else f"booking money {_words(plan['booking'], False)}")
            one_en = (f" One-time payment with {_pct(plan['one_time_pct'])}% off: {_words(r['one_time'], False)}."
                      if r["one_time"] else "")
            charged = [m for m, pct in plan["terms"].items() if pct]
            total_en = (" Total paid on installments: " + "; ".join(
                f"{m} months {_words(r['totals'][m], False)}" for m in charged) + "; other terms cost the same as the price."
                if charged else " All installments are interest-free: the total is the same as the price.")
            paras.append(f"{plan['en']} — {r['en']}: total price {_words(r['price'], False)}. {down_en}, remaining "
                         f"{_words(r['rest'], False)}. Installments: {terms_en}.")
            paras.append(f"{plan['en']} — {r['en']} (price {_words(r['price'], False)}):{total_en}{one_en}")
        if plan.get("extra_bn"):
            paras.append(f"{plan['bn']} পেমেন্ট নোট: {plan['extra_bn']}")
            paras.append(f"{plan['en']} payment note: {plan['extra_en']}")
        return f"{plan['en']} — full payment plan / পেমেন্ট ও কিস্তির হিসাব", "\n\n".join(paras)


def plan_documents() -> list[tuple[str, str]]:
    return [plan_document(plan) for plan in PLANS]


# How the sample projects map to the project editor (same order as PLANS and DOCUMENTS[1:9]).
SAMPLE_META = [
    {"kind": "plot", "location": "Purbachal 300 Feet Road, Dhaka",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত এককালীন পরিশোধে ৮% ছাড়; ৫০% ডাউন পেমেন্টে ৫% ছাড়; ১০ কাঠায় রেজিস্ট্রেশনে ১ লাখ টাকা সহায়তা।",
     "offer_en": "Until 31 Dec 2026: 8% off one-time payment; 5% off with 50% down payment; Tk 1 lakh registration support on 10 katha."},
    {"kind": "flat", "location": "Bashundhara R/A Block L, Dhaka",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত বুকিংয়ে কার পার্কিং ফ্রি; এককালীন পরিশোধে আরও ৪% ছাড়।",
     "offer_en": "Bookings until 31 Dec 2026: free car parking; a further 4% off one-time payment."},
    {"kind": "flat", "location": "Uttara Sector 15, Dhaka",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত ফ্রি কিচেন কেবিনেট; এককালীন পরিশোধে ৩% ছাড়।",
     "offer_en": "Until 31 Dec 2026: free kitchen cabinets; 3% off one-time payment."},
    {"kind": "ready_flat", "location": "Mohammadpur, Dhaka",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত বুকিংয়ে ২ লাখ টাকা ছাড়।",
     "offer_en": "Tk 2 lakh off for bookings until 31 Dec 2026."},
    {"kind": "hotel_share", "location": "Inani Marine Drive, Cox's Bazar",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত আর্লি বার্ড ৫% ছাড়, আর প্রথম বছরে ১ রাত অতিরিক্ত ফ্রি থাকা।",
     "offer_en": "Until 31 Dec 2026: early-bird 5% off, plus 1 extra free night in the first year."},
    {"kind": "commercial", "location": "Mirpur 10, Dhaka",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত এককালীন পরিশোধে ৬% ছাড়।",
     "offer_en": "Until 31 Dec 2026: 6% off one-time payment."},
    {"kind": "duplex", "location": "Rajendrapur, Gazipur",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত ফ্রি ল্যান্ডস্কেপিং ও বাগান; এককালীন পরিশোধে ৫% ছাড়।",
     "offer_en": "Until 31 Dec 2026: free landscaping and garden; 5% off one-time payment."},
    {"kind": "plot", "location": "Savar, beside the Bangshi river",
     "offer_bn": "৩১ ডিসেম্বর ২০২৬ পর্যন্ত এককালীন পরিশোধে ১০% ছাড়।",
     "offer_en": "Until 31 Dec 2026: 10% off one-time payment."},
]
# The all-offers summary is generated from the projects (so an edited offer is never stale there).
DOCUMENTS = [d for d in DOCUMENTS if "all current offers" not in d[0]]
