"""Sample doctors for a Bangladeshi multi-specialty clinic (fictional people), loaded from the Appointments page."""

import booking

# (name, department, qualification, expertise, fee, slot_minutes, schedule)
SAMPLE_DOCTORS = [
    ("ডা. কামরুল হাসান", "Medicine (মেডিসিন)", "MBBS, FCPS (Medicine)",
     "জ্বর, সর্দি-কাশি, ডায়াবেটিস, সাধারণ অসুখ", 700, 10, "sat-thu 09:00-13:00"),
    ("ডা. শাহনাজ পারভীন", "Medicine (মেডিসিন)", "MBBS, MD (Internal Medicine)",
     "উচ্চ রক্তচাপ, ডায়াবেটিস, থাইরয়েড, দুর্বলতা", 800, 15, "sat, mon, wed 17:00-21:00"),
    ("ডা. রফিকুল ইসলাম", "Medicine (মেডিসিন)", "MBBS, FCPS, FRCP",
     "দীর্ঘমেয়াদি জ্বর, টাইফয়েড, ডেঙ্গু, বয়স্কদের সমস্যা", 1000, 15, "sun, tue, thu 17:00-20:00"),
    ("ডা. ফারহানা আহমেদ", "Cardiology (হৃদরোগ)", "MBBS, MD (Cardiology)",
     "বুকে ব্যথা, উচ্চ রক্তচাপ, বুক ধড়ফড়, হার্টের সমস্যা", 1200, 20, "sat, mon, wed 16:00-20:00"),
    ("ডা. আসিফ মাহমুদ", "Cardiology (হৃদরোগ)", "MBBS, FCPS (Cardiology), FACC",
     "হার্ট অ্যাটাকের পরের চিকিৎসা, রিং পরানো রোগী, শ্বাসকষ্ট", 1500, 20, "sun-thu 10:00-13:00"),
    ("ডা. মাহমুদ রহমান", "Neurology (নিউরোলজি)", "MBBS, FCPS (Neurology)",
     "মাথাব্যথা, মাইগ্রেন, মাথা ঘোরা, স্ট্রোক, খিঁচুনি, স্নায়ুর সমস্যা", 1000, 15, "sun-thu 10:00-14:00"),
    ("ডা. তানজিলা হক", "Neurology (নিউরোলজি)", "MBBS, MD (Neurology)",
     "হাত-পা অবশ, ঝিঁঝিঁ ধরা, পারকিনসন, ঘুমের সমস্যা", 1200, 20, "sat, tue 17:00-21:00"),
    ("ডা. নুসরাত জাহান", "Pediatrics (শিশু)", "MBBS, DCH",
     "১৪ বছর পর্যন্ত শিশুদের চিকিৎসা, টিকা", 800, 15, "sun, tue, thu 15:00-19:00"),
    ("ডা. সাইফুল আলম", "Pediatrics (শিশু)", "MBBS, FCPS (Pediatrics)",
     "নবজাতক, শিশুর জ্বর, নিউমোনিয়া, ডায়রিয়া, ওজন না বাড়া", 900, 15, "sat-thu 10:00-13:00"),
    ("ডা. রুমানা আক্তার", "Gynecology & Obstetrics (গাইনি)", "MBBS, FCPS (Obs & Gynae)",
     "গর্ভকালীন চেকআপ, মাসিকের সমস্যা, বন্ধ্যাত্ব", 1000, 20, "sat-wed 16:00-20:00"),
    ("ডা. সেলিনা চৌধুরী", "Gynecology & Obstetrics (গাইনি)", "MBBS, MS (Obs & Gynae)",
     "নরমাল ডেলিভারি, সিজার পরবর্তী চেকআপ, জরায়ুর টিউমার", 1200, 20, "sun, tue, thu 10:00-13:00"),
    ("ডা. জাহিদ হোসেন", "Orthopedics (হাড় ও জোড়া)", "MBBS, MS (Orthopedics)",
     "হাড় ভাঙা, কোমর ব্যথা, হাঁটু ব্যথা, বাত", 1000, 15, "sat, mon, wed 10:00-14:00"),
    ("ডা. মেহেদী হাসান", "Orthopedics (হাড় ও জোড়া)", "MBBS, D-Ortho, FCPS",
     "খেলাধুলার আঘাত, লিগামেন্ট, ঘাড় ও কাঁধ ব্যথা", 1000, 15, "sun, tue, thu 17:00-21:00"),
    ("ডা. লায়লা নাসরিন", "Dermatology (চর্ম ও যৌন)", "MBBS, DDV, FCPS (Dermatology)",
     "ব্রণ, এলার্জি, চুলকানি, একজিমা, চুল পড়া", 900, 10, "sat-thu 17:00-20:00"),
    ("ডা. ইমরান খান", "Dermatology (চর্ম ও যৌন)", "MBBS, MD (Dermatology)",
     "সোরিয়াসিস, ছত্রাক সংক্রমণ, দাগ, ত্বকের লেজার চিকিৎসা", 1000, 15, "fri 10:00-14:00, 16:00-20:00"),
    ("ডা. আরিফুল হক", "ENT (নাক কান গলা)", "MBBS, DLO, FCPS (ENT)",
     "কানে কম শোনা, সাইনাস, টনসিল, গলা ব্যথা, নাক বন্ধ", 800, 15, "sat-thu 09:00-12:00"),
    ("ডা. সাবরিনা ইসলাম", "ENT (নাক কান গলা)", "MBBS, MS (ENT)",
     "কানে পুঁজ, মাথা ঘোরা (কানের), কণ্ঠস্বরের সমস্যা", 900, 15, "sun, wed 16:00-19:00"),
    ("ডা. মোস্তফা কামাল", "Ophthalmology (চক্ষু)", "MBBS, DO, FCPS (Eye)",
     "চোখে কম দেখা, ছানি, চশমা, চোখ লাল হওয়া", 800, 10, "sat-thu 10:00-13:00"),
    ("ডা. নাজনীন সুলতানা", "Ophthalmology (চক্ষু)", "MBBS, MS (Ophthalmology)",
     "গ্লুকোমা, ডায়াবেটিক রেটিনোপ্যাথি, শিশুদের চোখ", 1000, 15, "mon, thu 17:00-20:00"),
    ("ডা. হাবিবুর রহমান", "Gastroenterology (পরিপাকতন্ত্র)", "MBBS, MD (Gastroenterology)",
     "গ্যাস্ট্রিক, পেট ব্যথা, আলসার, কোষ্ঠকাঠিন্য, লিভারের সমস্যা", 1200, 20, "sat, mon, wed 17:00-21:00"),
    ("ডা. শারমিন আক্তার", "Gastroenterology (পরিপাকতন্ত্র)", "MBBS, FCPS (Medicine), MD (Hepatology)",
     "জন্ডিস, হেপাটাইটিস, ফ্যাটি লিভার", 1200, 20, "sun, tue 10:00-13:00"),
    ("ডা. তারেক আজিজ", "Nephrology (কিডনি)", "MBBS, MD (Nephrology)",
     "কিডনি রোগ, প্রস্রাবে প্রোটিন, ডায়ালাইসিস রোগী", 1200, 20, "sun, tue, thu 16:00-19:00"),
    ("ডা. মনিরুজ্জামান", "Urology (মূত্ররোগ)", "MBBS, MS (Urology)",
     "কিডনিতে পাথর, প্রস্রাবে জ্বালাপোড়া, প্রোস্টেট", 1200, 20, "sat, mon, wed 10:00-13:00"),
    ("ডা. সুমাইয়া রহমান", "Endocrinology (হরমোন ও ডায়াবেটিস)", "MBBS, MD (Endocrinology)",
     "ডায়াবেটিস, থাইরয়েড, ওজন বৃদ্ধি, হরমোনের সমস্যা", 1200, 20, "sat-wed 17:00-20:00"),
    ("ডা. আব্দুল্লাহ আল মামুন", "Pulmonology (বক্ষব্যাধি)", "MBBS, MD (Chest)",
     "হাঁপানি, দীর্ঘ কাশি, শ্বাসকষ্ট, যক্ষ্মা, সিওপিডি", 1000, 15, "sun-thu 16:00-19:00"),
    ("ডা. ফাহমিদা খানম", "Psychiatry (মানসিক স্বাস্থ্য)", "MBBS, MD (Psychiatry)",
     "দুশ্চিন্তা, বিষণ্নতা, ঘুম না হওয়া, মাদকাসক্তি", 1500, 30, "sat, mon, wed 15:00-19:00"),
    ("ডা. নাসির উদ্দিন", "General Surgery (সার্জারি)", "MBBS, FCPS (Surgery)",
     "হার্নিয়া, অ্যাপেন্ডিক্স, পিত্তথলির পাথর, টিউমার", 1000, 15, "sat-thu 11:00-13:00"),
    ("ডা. রাশেদা বেগম", "Oncology (ক্যান্সার)", "MBBS, FCPS (Radiotherapy)",
     "ক্যান্সার স্ক্রিনিং, কেমোথেরাপি পরামর্শ, স্তনে চাকা", 1500, 30, "sun, tue 15:00-18:00"),
    ("ডা. আহসান হাবীব", "Dental (দন্ত)", "BDS, FCPS (Dental Surgery)",
     "দাঁত ব্যথা, রুট ক্যানাল, দাঁত তোলা, স্কেলিং", 700, 30, "sat-thu 10:00-14:00, 17:00-20:00"),
    ("ডা. তাসলিমা নূর", "Dental (দন্ত)", "BDS, MS (Orthodontics)",
     "আঁকাবাঁকা দাঁত, ব্রেস, শিশুদের দাঁত", 800, 30, "fri, sat 15:00-20:00"),
    ("ডা. কাজী সোহেল", "Physical Medicine (ফিজিওথেরাপি)", "MBBS, FCPS (Physical Medicine)",
     "কোমর ও ঘাড় ব্যথা, প্যারালাইসিস পরবর্তী থেরাপি, ফ্রোজেন শোল্ডার", 800, 20, "sat-thu 09:00-12:00"),
    ("ডা. নাদিয়া সুলতানা", "Nutrition (পুষ্টি ও ডায়েট)", "MBBS, MSc (Nutrition)",
     "ওজন কমানো, ডায়াবেটিস ডায়েট, গর্ভকালীন খাবার", 600, 20, "sun, tue, thu 16:00-19:00"),
    ("ডা. মাসুদ পারভেজ", "Rheumatology (বাতব্যথা)", "MBBS, MD (Rheumatology)",
     "আর্থ্রাইটিস, গেঁটে বাত, লুপাস, জয়েন্ট ফোলা", 1200, 20, "mon, wed 16:00-20:00"),
    ("ডা. জান্নাতুল ফেরদৌস", "Hematology (রক্তরোগ)", "MBBS, FCPS (Hematology)",
     "রক্তশূন্যতা, থ্যালাসেমিয়া, প্লাটিলেট কমে যাওয়া", 1200, 20, "sat, thu 10:00-13:00"),
]


def load_sample_doctors(business: str) -> int:
    """Add the sample doctors that this business does not have yet (matched by name). Returns how many were added."""
    have = {d["name"] for d in booking.doctors(business)}
    added = 0
    for name, dept, qual, expertise, fee, slot, schedule in SAMPLE_DOCTORS:
        if name in have:
            continue
        booking.save_doctor(dict(name=name, department=dept, qualification=qual, expertise=expertise, fee=fee,
                                 slot_minutes=slot, schedule=schedule, leave_dates="", active=1), business)
        added += 1
    return added
