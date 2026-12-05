import { useAuthStore } from "@/store/authStore";

export type Lang = "id" | "en";

/**
 * Lightweight app i18n. Strings are keyed once here; components read the active language from
 * the auth store (flipped by the TopBar LangToggle) so switching ID/EN re-renders the whole app
 * — including input placeholders. `{var}` placeholders are filled from `vars`.
 */
const STRINGS = {
  // bottom nav
  "nav.speak": { en: "Practice", id: "Latihan" },
  "nav.translate": { en: "Translator", id: "Translator" },
  "nav.kanji": { en: "Kanji", id: "Kanji" },
  "nav.learn": { en: "Learn", id: "Belajar" },
  "nav.you": { en: "You", id: "Kamu" },

  // per-page onboarding intros
  // streak celebration modal
  "streak.celebrate.days": { en: "days active", id: "hari aktif" },
  "streak.celebrate.title": { en: "You're on fire! 🔥", id: "Lagi semangat! 🔥" },
  "streak.celebrate.subtitle": {
    en: "Streak updated for today. Keep the chain going — come back tomorrow!",
    id: "Streak hari ini diperbarui. Pertahankan rantainya — kembali besok ya!",
  },
  "streak.celebrate.titleNew": { en: "Streak started! 🔥", id: "Streak dimulai! 🔥" },
  "streak.celebrate.cta": { en: "Continue", id: "Lanjut" },

  "intro.profile.title": { en: "Your home base", id: "Markas kamu" },
  "intro.profile.desc": {
    en: "Track your daily streak and energy, and manage your profile here.",
    id: "Pantau streak harian dan energimu, serta atur profil di sini.",
  },
  "intro.kanji.title": { en: "Train your kanji", id: "Latih kanji-mu" },
  "intro.kanji.desc": {
    en: "Type or say the reading. Smart review brings back what you need, spaced over time.",
    id: "Ketik atau ucapkan bacaannya. Ulasan pintar memunculkan yang kamu butuhkan secara berkala.",
  },
  "intro.translator.title": { en: "Talk with anyone", id: "Bicara dengan siapa saja" },
  "intro.translator.desc": {
    en: "Tap your side or theirs, speak, and hear the translation out loud — great for staff and shops.",
    id: "Ketuk sisimu atau lawan bicara, ucapkan, dan dengar terjemahannya — pas untuk staf dan toko.",
  },

  // voice translator
  "translator.you": { en: "You", id: "Kamu" },
  "translator.new": { en: "New", id: "Baru" },
  "translator.empty": {
    en: "Tap a side and speak — the translation appears and plays out loud.",
    id: "Ketuk satu sisi lalu bicara — terjemahannya muncul dan dibacakan.",
  },
  "translator.hint": {
    en: "Tap a side to talk · it stops when you pause",
    id: "Ketuk satu sisi untuk bicara · berhenti saat kamu jeda",
  },
  "translator.thinking": { en: "Translating…", id: "Menerjemahkan…" },
  "translator.connecting": { en: "Connecting…", id: "Menyambungkan…" },
  "translator.left": { en: "{t} left", id: "sisa {t}" },
  "translator.micBlocked": {
    en: "Microphone blocked — allow mic access to talk.",
    id: "Mikrofon diblokir — izinkan akses mik untuk bicara.",
  },
  "translator.errorGeneric": {
    en: "Connection issue — try again.",
    id: "Masalah koneksi — coba lagi.",
  },

  // common
  "common.close": { en: "Close", id: "Tutup" },
  "common.retry": { en: "Retry", id: "Coba lagi" },
  "common.loading": { en: "Loading…", id: "Memuat…" },
  "common.comingSoon": { en: "coming soon", id: "segera hadir" },

  // kanji review
  "kanji.title": { en: "Kanji review", id: "Latihan Kanji" },
  "kanji.dueDeck": { en: "{due} due · {deck} deck", id: "{due} sisa · {deck} kartu" },
  "kanji.sessionProgress": {
    en: "{left} left · {total} this session",
    id: "{left} sisa · {total} sesi",
  },
  "kanji.loading": { en: "Loading your deck…", id: "Memuat dek kamu…" },
  "kanji.loadError": { en: "Could not load cards: {err}", id: "Gagal memuat kartu: {err}" },
  "kanji.noneDue": { en: "No cards due", id: "Tidak ada kartu" },
  "kanji.deckCleared": { en: "Deck cleared!", id: "Dek selesai!" },
  "kanji.sessionComplete": { en: "Session complete!", id: "Sesi selesai!" },
  "kanji.sessionCompleteDetail": {
    en: "You reviewed {count} kanji this round.{more}",
    id: "Kamu meninjau {count} kanji sesi ini.{more}",
  },
  "kanji.sessionMoreDue": {
    en: " {due} more ready to review.",
    id: " {due} kartu lagi siap ditinjau.",
  },
  "kanji.sessionAllCaughtUp": {
    en: " You're all caught up for now.",
    id: " Kamu sudah up to date untuk sekarang.",
  },
  "kanji.doneForToday": { en: "Done for now", id: "Cukup dulu" },
  "kanji.emptyTitle": { en: "All caught up", id: "Sudah selesai semua" },
  "kanji.emptyBody": {
    en: "{deck} kanji in your deck — nothing's ready to review right now. Come back a little later.",
    id: "{deck} kanji di dek kamu — belum ada yang siap ditinjau sekarang. Mampir lagi nanti ya.",
  },
  "kanji.deckInfo": {
    en: "{deck} kanji in your deck · {due} ready",
    id: "{deck} kanji di dek kamu · {due} siap",
  },
  "kanji.deckSettingUp": {
    en: "Your deck is being set up from the material library.",
    id: "Dek kamu sedang disiapkan dari pustaka materi.",
  },
  "kanji.reviewMore": { en: "Review more", id: "Tinjau lagi" },
  "kanji.checkAgain": { en: "Check again", id: "Cek lagi" },
  "kanji.smartOrder": { en: "Smart order", id: "Urutan pintar" },
  "kanji.smartOrderHint": {
    en: "Order cards from your recall history",
    id: "Urutkan kartu dari riwayat ingatanmu",
  },

  // recall panel
  "recall.prompt": { en: "type or speak the reading", id: "ketik atau ucapkan bacaannya" },
  "recall.listening": { en: "listening…", id: "mendengarkan…" },
  "recall.placeholder": { en: "type reading… (hon → ほん)", id: "ketik bacaan… (hon → ほん)" },
  "recall.check": { en: "Check", id: "Cek" },
  "recall.dontKnow": { en: "I don’t know — show answer", id: "Tidak tahu — lihat jawaban" },
  "recall.speak": { en: "Speak your answer", id: "Ucapkan jawabanmu" },
  "recall.stop": { en: "Stop listening", id: "Berhenti mendengarkan" },
  "recall.listenLive": { en: "Listening for your answer", id: "Mendengarkan jawabanmu" },
  "recall.sttEcho": {
    en: "We heard “{heard}” (the kanji) — say the reading, e.g. ひと, or type it below.",
    id: "Yang terdengar “{heard}” (kanji) — ucapkan bacanya, mis. ひと, atau ketik di bawah.",
  },
  "recall.sttEmpty": {
    en: "Couldn't catch that — try again or type your answer.",
    id: "Tidak terdengar — coba lagi atau ketik jawabanmu.",
  },
  "recall.processing": { en: "processing…", id: "memproses…" },
  "recall.sttNoSpeech": {
    en: "No speech detected — tap the mic and speak clearly.",
    id: "Tidak ada suara — ketuk mikrofon dan ucapkan dengan jelas.",
  },
  "recall.sttDenied": {
    en: "Microphone access denied — please allow it in browser settings.",
    id: "Akses mikrofon ditolak — izinkan di pengaturan browser.",
  },
  "recall.sttError": {
    en: "Mic error — try again or type your answer.",
    id: "Error mikrofon — coba lagi atau ketik jawabanmu.",
  },
  "recall.sttQuota": {
    en: "Daily voice limit reached — type your answer instead.",
    id: "Batas suara harian tercapai — ketik jawabanmu saja.",
  },

  // reveal panel
  "reveal.study": { en: "Study this kanji", id: "Pelajari kanji ini" },
  "reveal.attempts": {
    en: "{n} attempts logged for this kanji",
    id: "{n} percobaan tercatat untuk kanji ini",
  },

  // study modal
  "study.tabLearn": { en: "Listen & write", id: "Dengar & tulis" },
  "study.tabExplain": { en: "Explain", id: "Penjelasan" },
  "study.loadingSamples": { en: "Loading samples…", id: "Memuat contoh…" },
  "study.audioFailed": {
    en: "Couldn't play the audio. Tap the speaker to try again.",
    id: "Audio tidak bisa diputar. Ketuk ikon suara untuk mencoba lagi.",
  },
  "study.noReading": { en: "No reading to play yet", id: "Belum ada bacaan untuk diputar" },
  "study.explainFailed": {
    en: "We couldn't load the explanation.",
    id: "Penjelasan gagal dimuat.",
  },
  "study.explainEmpty": { en: "Explanation not available yet.", id: "Penjelasan belum tersedia." },

  // placeholder feature pages
  "placeholder.back": { en: "Back to home", id: "Kembali ke beranda" },
  "placeholder.default": {
    en: "This feature slice is on the roadmap — check back soon.",
    id: "Fitur ini ada di peta jalan — nantikan ya.",
  },
  "placeholder.speakDesc": {
    en: "Practice conversations with live feedback — your speaking slice is next.",
    id: "Latih percakapan dengan umpan balik langsung — fitur bicara segera hadir.",
  },
  "placeholder.translateDesc": {
    en: "Two-way interpreter for travel and daily life in Japan.",
    id: "Penerjemah dua arah untuk perjalanan dan kehidupan sehari-hari di Jepang.",
  },
  "placeholder.learnDesc": {
    en: "Grammar drills and your RAG tutor — grounded in your materials.",
    id: "Latihan tata bahasa dan tutor RAG — berdasarkan materimu.",
  },

  // quota / genki
  "quota.comeBackTomorrow": {
    en: "Come back tomorrow — your energy refills at midnight.",
    id: "Kembali besok ya — energimu terisi lagi di tengah malam.",
  },
  "quota.tokensBlocked.title": {
    en: "Today's AI energy is used up",
    id: "Energi AI hari ini habis",
  },
  "quota.tokensBlocked.body": {
    en: "Explain, smart order, and other AI features pause until tomorrow. Basic kanji review still works.",
    id: "Penjelasan, urutan pintar, dan fitur AI lain istirahat sampai besok. Latihan kanji dasar tetap bisa.",
  },
  "quota.audioBlocked.title": {
    en: "Today's voice energy is used up",
    id: "Energi suara hari ini habis",
  },
  "quota.audioBlocked.body": {
    en: "Playback and speaking features pause until tomorrow.",
    id: "Putar suara dan fitur bicara istirahat sampai besok.",
  },
  "quota.smartOrderOff": {
    en: "Smart order needs AI energy — back tomorrow",
    id: "Urutan pintar butuh energi AI — besok lagi ya",
  },

  // ── Lessons (path + player, FE 31/32) ──────────────────────────────────────
  "lessons.path.title": { en: "Learn", id: "Belajar" },
  "lessons.empty.title": { en: "Lessons are being prepared", id: "Materi sedang disiapkan" },
  "lessons.empty.body": { en: "Check back soon!", id: "Cek lagi nanti ya!" },
  "lessons.offline": { en: "Connect to the internet to learn.", id: "Sambungkan internet untuk belajar." },
  "lessons.chapterNo": { en: "Chapter {n}", id: "Bab {n}" },
  "lessons.parts": { en: "{done}/{total} lessons", id: "{done}/{total} pelajaran" },
  "lessons.start": { en: "Start", id: "Mulai" },
  "lessons.continue": { en: "Continue", id: "Lanjut" },
  "lessons.replay": { en: "Replay", id: "Ulangi" },
  "lessons.locked.title": { en: "Not unlocked yet", id: "Belum terbuka" },
  "lessons.locked.body": { en: "Finish the previous lesson first.", id: "Selesaikan pelajaran sebelumnya dulu ya." },
  "lessons.locked.ok": { en: "OK", id: "Oke" },
  "lessons.bestAccuracy": { en: "Best: {pct}%", id: "Terbaik: {pct}%" },
  "lessons.popover.count": { en: "{count} questions · +{xp} XP", id: "{count} soal · +{xp} XP" },

  // player
  "lessons.quit.title": { en: "Quit the lesson?", id: "Keluar dari pelajaran?" },
  "lessons.quit.body": { en: "Your progress in this lesson is saved.", id: "Progres di pelajaran ini tersimpan." },
  "lessons.quit.confirm": { en: "Quit", id: "Keluar" },
  "lessons.quit.cancel": { en: "Stay", id: "Lanjut belajar" },
  "lessons.check": { en: "CHECK", id: "PERIKSA" },
  "lessons.next": { en: "CONTINUE", id: "LANJUT" },
  "lessons.correct": { en: "Nicely done!", id: "Bagus sekali!" },
  "lessons.wrong": { en: "Almost!", id: "Hampir benar!" },
  "lessons.yourAnswer": { en: "Your answer:", id: "Jawabanmu:" },
  "lessons.correctAnswer": { en: "Correct answer:", id: "Jawaban benar:" },
  "lessons.meaning": { en: "Meaning", id: "Arti" },
  "lessons.playAudio": { en: "Play audio", id: "Putar suara" },
  "lessons.askWhy": { en: "Why?", id: "Tanya?" },
  "lessons.loadError": { en: "Couldn't load the lesson.", id: "Gagal memuat pelajaran." },

  // instructions per type
  "lessons.inst.mcq": { en: "Complete the sentence", id: "Lengkapi kalimatnya" },
  "lessons.inst.fill_blank": { en: "Fill in the blank", id: "Lengkapi bagian kosong" },
  "lessons.inst.transform": { en: "Change the form", id: "Ubah bentuknya" },
  "lessons.inst.translate_word": { en: "Write it in Japanese", id: "Tulis dalam bahasa Jepang" },
  "lessons.inst.build_sentence": { en: "Build the sentence", id: "Susun kalimat" },
  "lessons.inst.listen_choose": { en: "Tap what you hear", id: "Ketuk yang kamu dengar" },
  "lessons.inst.match_pairs": { en: "Match the pairs", id: "Cocokkan pasangan" },
  "lessons.inst.speak_repeat": { en: "Say this sentence", id: "Ucapkan kalimat ini" },
  "lessons.typeHere": { en: "type here…", id: "ketik di sini…" },
  "lessons.candidates": { en: "Katakana and kanji suggestions", id: "Saran katakana dan kanji" },
  "lessons.skip": { en: "Skip", id: "Lewati" },
  "lessons.listening": { en: "Listening…", id: "Mendengarkan…" },
  "lessons.speakInstead": { en: "Speak instead", id: "Ucapkan saja" },
  "lessons.typeInstead": { en: "Type instead", id: "Ketik saja" },
  "lessons.explanation": { en: "Explain my answer", id: "Jelaskan jawabanku" },
  "lessons.explain.related": { en: "Related words", id: "Kata terkait" },
  "lessons.explain.empty": { en: "No explanation stored for this item yet.", id: "Belum ada penjelasan untuk soal ini." },
  "lessons.report.flag": { en: "Report a problem", id: "Laporkan masalah" },
  "lessons.matchProgress": { en: "{done}/{total} matched", id: "{done}/{total} cocok" },
  "lessons.tapToBuild": { en: "Tap the words below", id: "Ketuk kata di bawah" },

  // result / report
  "lessons.report.title": { en: "Something wrong?", id: "Ada yang salah?" },
  "lessons.report.wrong_answer": { en: "Wrong answer", id: "Jawaban salah" },
  "lessons.report.bad_audio": { en: "Bad audio", id: "Audio buruk" },
  "lessons.report.typo": { en: "Typo", id: "Salah ketik / typo" },
  "lessons.report.unclear": { en: "Confusing", id: "Membingungkan" },
  "lessons.report.other": { en: "Other", id: "Lainnya" },
  "lessons.report.comment": { en: "comment (optional)", id: "komentar (opsional)" },
  "lessons.report.send": { en: "SEND", id: "KIRIM" },
  "lessons.report.thanks.title": { en: "Thank you!", id: "Terima kasih!" },
  "lessons.report.thanks.body": { en: "Your report will be reviewed before we make changes.", id: "Laporanmu akan ditinjau dulu sebelum kami perbaiki." },

  // completion
  "lessons.done.title": { en: "Lesson complete!", id: "Pelajaran selesai!" },
  "lessons.done.titlePerfect": { en: "Flawless!", id: "Sempurna!" },
  "lessons.done.titleGood": { en: "Great job!", id: "Kerja bagus!" },
  "lessons.done.subtitle": { en: "Keep the momentum going.", id: "Pertahankan semangatnya." },
  "lessons.done.part": { en: "Part {n} of {total}", id: "Bagian {n} dari {total}" },
  "lessons.done.accuracy": { en: "Accuracy", id: "Ketepatan" },
  "lessons.done.time": { en: "Time", id: "Waktu" },
  "lessons.done.perfect": { en: "Perfect! ⭐⭐⭐", id: "Sempurna! ⭐⭐⭐" },
  "lessons.done.nextPart": { en: "Continue", id: "Lanjutkan" },
  "lessons.done.backToPath": { en: "Done", id: "Selesai" },
  "lessons.chapterDone.title": { en: "Chapter complete! 🎊", id: "Bab selesai! 🎊" },
  "lessons.chapterDone.subtitle": { en: "The next chapter is unlocked.", id: "Bab berikutnya terbuka." },

  // AI Tutor (F1)
  "tutor.title": { en: "AI Tutor", id: "Tutor AI" },
  "tutor.entry.title": { en: "Talk with your Japanese companion", id: "Ngobrol dengan teman Jepang-mu" },
  "tutor.entry.subtitle": { en: "Pick a way to chat — or just start talking.", id: "Pilih cara ngobrol — atau langsung bicara." },
  "tutor.entry.freeTalk": { en: "Free talk", id: "Ngobrol bebas" },
  "tutor.entry.roleplay": { en: "Roleplay", id: "Bermain peran" },
  "tutor.entry.levelQ": { en: "How much Japanese do you know?", id: "Seberapa banyak bahasa Jepang yang kamu tahu?" },
  "tutor.level.new": { en: "New", id: "Baru" },
  "tutor.level.some": { en: "Some", id: "Sedikit" },
  "tutor.level.comfy": { en: "Comfy", id: "Lancar" },
  "tutor.status.connecting": { en: "Connecting…", id: "Menyambungkan…" },
  "tutor.status.listening": { en: "Listening…", id: "Mendengarkan…" },
  "tutor.status.thinking": { en: "Thinking…", id: "Berpikir…" },
  "tutor.status.speaking": { en: "Speaking…", id: "Berbicara…" },
  "tutor.takeYourTime": { en: "Take your time…", id: "Santai saja…" },
  "tutor.live.listening": { en: "Listening — just talk", id: "Mendengarkan — langsung bicara saja" },
  "tutor.live.youSpeaking": { en: "I hear you…", id: "Aku dengar…" },
  "tutor.live.speaking": { en: "Speaking — you can interrupt", id: "Berbicara — kamu boleh memotong" },
  "tutor.live.muted": { en: "Mic muted", id: "Mik dimatikan" },
  "tutor.live.mute": { en: "Mute microphone", id: "Matikan mikrofon" },
  "tutor.live.unmute": { en: "Unmute microphone", id: "Nyalakan mikrofon" },
  "tutor.live.justTalk": {
    en: "Hands-free: the mic stays on. Speak any time, even while the tutor is talking.",
    id: "Tanpa tombol: mik tetap menyala. Bicara kapan saja, bahkan saat tutor sedang bicara.",
  },
  "tutor.live.unavailable": {
    en: "The live tutor can't start right now.",
    id: "Tutor langsung belum bisa dimulai sekarang.",
  },
  "tutor.live.useClassic": { en: "Use tap-to-talk instead", id: "Pakai mode ketuk-untuk-bicara" },
  "tutor.you": { en: "You", id: "Kamu" },
  "tutor.tutor": { en: "Tutor", id: "Tutor" },
  "tutor.end": { en: "End", id: "Selesai" },
  "tutor.want": { en: 'Want to say "{phrase}"?', id: 'Mau bilang "{phrase}"?' },
  "tutor.pace.slower": { en: "Slowing down a touch 🐢", id: "Pelan-pelan dulu 🐢" },
  "tutor.pace.faster": { en: "Picking up the pace ⚡", id: "Tambah cepat ⚡" },
  "tutor.left": { en: "{t} left", id: "sisa {t}" },
  "tutor.timeLeft": { en: "{t} left in this session", id: "sisa {t} di sesi ini" },
  "tutor.micBlocked": { en: "Microphone blocked — allow mic access to talk.", id: "Mikrofon diblokir — izinkan akses mik untuk bicara." },
  "tutor.errorGeneric": { en: "Something went wrong. Try again?", id: "Ada yang salah. Coba lagi?" },
  "tutor.recap.title": { en: "Nice session! 🎉", id: "Sesi yang bagus! 🎉" },
  "tutor.recap.minutes": { en: "{n} min practiced", id: "{n} mnt latihan" },
  "tutor.recap.wins": { en: "What went well", id: "Yang sudah bagus" },
  "tutor.recap.improve": { en: "To work on next time", id: "Untuk dilatih lain kali" },
  "tutor.recap.tip": { en: "Try this next time", id: "Coba ini lain kali" },
  "tutor.recap.fixes": { en: "Worth remembering", id: "Perlu diingat" },
  "tutor.recap.done": { en: "Done", id: "Selesai" },
  "tutor.quota.title": { en: "Daily limit reached", id: "Batas harian tercapai" },
  "tutor.quota.audioBody": {
    en: "You've used up today's voice time. Let's wrap up this session — your progress is saved.",
    id: "Waktu suara hari ini sudah habis. Mari akhiri sesi ini — progresmu tersimpan.",
  },
  "tutor.quota.tokensBody": {
    en: "You've reached today's usage limit. Let's wrap up this session — your progress is saved.",
    id: "Batas penggunaan hari ini tercapai. Mari akhiri sesi ini — progresmu tersimpan.",
  },
  "tutor.quota.end": { en: "End session", id: "Akhiri sesi" },
  "tutor.answerPrompt": {
    en: "Answer in Japanese — if you're stuck, say it in English and I'll help.",
    id: "Jawab dalam bahasa Jepang — kalau bingung, ucapkan dalam bahasa Inggris dan aku bantu.",
  },
  "tutor.speakOutLoud": { en: "Speak out loud", id: "Bicara dengan lantang" },
  "tutor.tapToStop": { en: "Tap again to stop", id: "Ketuk lagi untuk berhenti" },
  "tutor.tapToSpeak": { en: "Tap to speak", id: "Ketuk untuk bicara" },
  "tutor.dontKnow": { en: "Don't know what to say?", id: "Bingung mau bilang apa?" },
  "tutor.tapHere": { en: "Tap here", id: "Ketuk di sini" },

  // Exam practice (spec 005). The ONLY place allowed to name a JLPT level (constitution P12
  // exception): it is visible only to users an admin enabled (`/me.exam_access`).
  "nav.exam": { en: "Exam", id: "Ujian" },
  "exam.title": { en: "JLPT N5 practice", id: "Latihan JLPT N5" },
  "exam.intro": {
    en: "A mock exam in the real layout, practice by part, and an estimate of your score.",
    id: "Simulasi dengan format asli, latihan per bagian, dan perkiraan skormu.",
  },
  "exam.error": { en: "Couldn't load. Try again?", id: "Gagal memuat. Coba lagi?" },
  "exam.retry": { en: "Try again", id: "Coba lagi" },
  "exam.prediction.title": { en: "Estimated score", id: "Perkiraan skor" },
  "exam.estimateLabel": { en: "An estimate, not an official score", id: "Perkiraan, bukan skor resmi" },
  "exam.prediction.notEnough": {
    en: "Not enough data yet: answer at least {n} items here ({a} so far).",
    id: "Data belum cukup: jawab minimal {n} soal di bagian ini (baru {a}).",
  },
  "exam.prediction.likelihood": { en: "Chance to pass: {p}%", id: "Peluang lulus: {p}%" },
  "exam.prediction.range": { en: "range {low}–{high}", id: "kisaran {low}–{high}" },
  "exam.section.language": { en: "Language knowledge & reading", id: "Pengetahuan bahasa & membaca" },
  "exam.section.listening": { en: "Listening", id: "Mendengar" },
  "exam.section.total": { en: "Total", id: "Total" },
  "exam.passMark": { en: "pass mark {n}", id: "batas lulus {n}" },
  "exam.simulation.title": { en: "Full mock exam", id: "Simulasi lengkap" },
  "exam.simulation.desc": {
    en: "Three timed parts: 20 + 40 + 30 minutes. Listening audio plays once.",
    id: "Tiga bagian bertimer: 20 + 40 + 30 menit. Audio choukai diputar sekali.",
  },
  "exam.simulation.start": { en: "Start mock exam", id: "Mulai simulasi" },
  "exam.simulation.resume": { en: "Resume mock exam", id: "Lanjutkan simulasi" },
  "exam.practice.title": { en: "Practice by part", id: "Latihan per bagian" },
  "exam.practice.desc": {
    en: "The key and explanation appear right after each answer; audio can be replayed.",
    id: "Kunci dan penjelasan muncul setelah setiap jawaban; audio bisa diputar ulang.",
  },
  "exam.practice.byType": { en: "Or pick a question type", id: "Atau pilih jenis soal" },
  "exam.review.title": { en: "Retry your misses", id: "Ulangi yang salah" },
  "exam.review.count": { en: "{n} items waiting", id: "{n} soal menunggu" },
  "exam.review.empty": { en: "No misses waiting. 🎉", id: "Tidak ada soal salah yang menunggu. 🎉" },
  "exam.review.start": { en: "Practice them", id: "Latih ulang" },
  "exam.review.list": { en: "See the list", id: "Lihat daftar" },
  "exam.review.yourAnswer": { en: "You chose: {a}", id: "Pilihanmu: {a}" },
  "exam.review.back": { en: "Back", id: "Kembali" },
  "exam.review.sentence": { en: "Complete sentence", id: "Kalimat lengkap" },
  "exam.review.passage": { en: "Reading text", id: "Teks bacaan" },
  "exam.review.romaji": { en: "Romaji", id: "Romaji" },
  "exam.review.yourChoice": { en: "your answer", id: "jawabanmu" },
  "exam.review.key": { en: "correct", id: "benar" },
  "exam.history.title": { en: "History", id: "Riwayat" },
  "exam.history.empty": { en: "No attempts yet.", id: "Belum ada percobaan." },
  "exam.history.simulation": { en: "Mock exam", id: "Simulasi" },
  "exam.history.practice": { en: "Practice", id: "Latihan" },
  "exam.history.resume": { en: "Unfinished, resume", id: "Belum selesai, lanjutkan" },
  "exam.history.answered": { en: "{a}/{t} answered", id: "{a}/{t} dijawab" },
  "exam.runner.part": { en: "Part {n} of {t}", id: "Bagian {n} dari {t}" },
  "exam.runner.question": { en: "Question {n} of {t}", id: "Soal {n} dari {t}" },
  "exam.runner.timeLeft": { en: "Time left", id: "Sisa waktu" },
  "exam.runner.prev": { en: "Previous", id: "Sebelumnya" },
  "exam.runner.next": { en: "Next", id: "Berikutnya" },
  "exam.runner.sheet": { en: "Answer sheet", id: "Lembar jawaban" },
  "exam.runner.endPart": { en: "End this part", id: "Akhiri bagian ini" },
  "exam.runner.endConfirm": {
    en: "{n} unanswered. A closed part cannot be reopened.",
    id: "{n} soal belum dijawab. Bagian yang ditutup tidak bisa dibuka lagi.",
  },
  "exam.runner.confirmEnd": { en: "Yes, end it", id: "Ya, akhiri" },
  "exam.runner.cancel": { en: "Cancel", id: "Batal" },
  "exam.runner.leave": { en: "Leave (resume later)", id: "Keluar (lanjutkan nanti)" },
  "exam.runner.breakTitle": { en: "Part {n} done", id: "Bagian {n} selesai" },
  "exam.runner.breakBody": {
    en: "Take a break if you need one. The next part's {m} minutes start only when you tap start.",
    id: "Istirahat dulu kalau perlu. Waktu {m} menit bagian berikutnya baru berjalan saat kamu mulai.",
  },
  "exam.runner.startPart": { en: "Start part {n}", id: "Mulai bagian {n}" },
  "exam.runner.play": { en: "Play audio", id: "Putar audio" },
  "exam.runner.replay": { en: "Play again", id: "Putar ulang" },
  "exam.runner.playing": { en: "Playing…", id: "Sedang diputar…" },
  "exam.runner.loadingAudio": { en: "Loading audio…", id: "Memuat audio…" },
  "exam.runner.played": { en: "Played (once only in the mock exam)", id: "Sudah diputar (sekali saja di simulasi)" },
  "exam.runner.audioFailed": { en: "Audio unavailable: read the transcript.", id: "Audio tidak tersedia: baca transkripnya." },
  "exam.runner.transcript": { en: "Transcript", id: "Transkrip" },
  "exam.runner.audioOptions": { en: "The choices are spoken in the audio.", id: "Pilihan jawaban diucapkan di audio." },
  "exam.runner.correct": { en: "Correct!", id: "Benar!" },
  "exam.runner.wrong": { en: "Not quite", id: "Belum tepat" },
  "exam.runner.answerIs": { en: "Answer: {a}", id: "Jawaban: {a}" },
  "exam.runner.finish": { en: "Finish and see results", id: "Selesai & lihat hasil" },
  "exam.runner.closed": { en: "This part is closed.", id: "Bagian ini sudah ditutup." },
  "exam.runner.shortfall": {
    en: "Some question types have fewer items than the real test.",
    id: "Beberapa jenis soal punya lebih sedikit soal daripada ujian asli.",
  },
  "exam.result.title": { en: "Results", id: "Hasil" },
  "exam.result.passed": { en: "Pass (estimate) 🎉", id: "Lulus (perkiraan) 🎉" },
  "exam.result.notYet": { en: "Not yet, keep going! 💪", id: "Belum lulus, terus semangat! 💪" },
  "exam.result.practiceScore": { en: "{c} of {t} right", id: "{c} dari {t} benar" },
  "exam.result.byType": { en: "By question type", id: "Per jenis soal" },
  "exam.result.weakest": { en: "Practice these most", id: "Paling perlu dilatih" },
  "exam.result.walkthrough": { en: "Walkthrough", id: "Pembahasan" },
  "exam.result.yourAnswer": { en: "Your answer: {a}", id: "Jawabanmu: {a}" },
  "exam.result.blank": { en: "(blank)", id: "(kosong)" },
  "exam.result.home": { en: "Back to exam home", id: "Kembali ke beranda ujian" },
} as const;

export type StringKey = keyof typeof STRINGS;

export function t(lang: string, key: StringKey, vars?: Record<string, string | number>): string {
  const l: Lang = lang === "id" ? "id" : "en";
  let s: string = STRINGS[key][l];
  if (vars) {
    for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, String(v));
  }
  return s;
}

/** Active UI language from the persisted auth store. */
export function useLang(): Lang {
  return useAuthStore((s) => (s.user?.ui_lang === "id" ? "id" : "en"));
}
