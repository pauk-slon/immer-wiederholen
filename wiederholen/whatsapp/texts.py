from dataclasses import dataclass

from wiederholen.school import Language


@dataclass(frozen=True)
class Texts:
    all_done: str
    type_answer: str
    type_number_or_answer: str
    options: str
    correct: str
    wrong: str
    next: str
    next_lesson: str
    lesson_finished: str
    streak_extended: str


TEXTS: dict[Language, Texts] = {
    "ru": Texts(
        all_done="На сегодня всё повторено 🎉 Приходите завтра!",
        type_answer="✍️ Напишите ответ",
        type_number_or_answer="✍️ Напишите номер или ответ",
        options="Варианты",
        correct="✅ Верно!",
        wrong="❌ Неверно. Правильно: *{answer}*",
        next="Дальше",
        next_lesson="Ещё урок",
        lesson_finished="🏁 Урок пройден: {correct} из {size}",
        streak_extended=" · 🔥 +1 день к серии",
    ),
    "en": Texts(
        all_done="You've reviewed everything for today 🎉 Come back tomorrow!",
        type_answer="✍️ Type your answer",
        type_number_or_answer="✍️ Type the number or the answer",
        options="Options",
        correct="✅ Correct!",
        wrong="❌ Wrong. Correct: *{answer}*",
        next="Next",
        next_lesson="One more lesson",
        lesson_finished="🏁 Lesson finished: {correct} of {size}",
        streak_extended=" · 🔥 +1 day to your streak",
    ),
    "tr": Texts(
        all_done="Bugünlük her şeyi tekrar ettiniz 🎉 Yarın görüşmek üzere!",
        type_answer="✍️ Cevabınızı yazın",
        type_number_or_answer="✍️ Numarayı veya cevabı yazın",
        options="Seçenekler",
        correct="✅ Doğru!",
        wrong="❌ Yanlış. Doğrusu: *{answer}*",
        next="Devam",
        next_lesson="Bir ders daha",
        lesson_finished="🏁 Ders bitti: {size} sorudan {correct} doğru",
        streak_extended=" · 🔥 Seriye +1 gün",
    ),
    "ar": Texts(
        all_done="راجعت كل شيء لهذا اليوم 🎉 عُد غدًا!",
        type_answer="✍️ اكتب إجابتك",
        type_number_or_answer="✍️ اكتب الرقم أو الإجابة",
        options="الخيارات",
        correct="✅ صحيح!",
        wrong="❌ خطأ. الصحيح: *{answer}*",
        next="التالي",
        next_lesson="درس آخر",
        lesson_finished="🏁 انتهى الدرس: {correct} من {size}",
        streak_extended=" · 🔥 يوم إضافي في سلسلتك",
    ),
}
