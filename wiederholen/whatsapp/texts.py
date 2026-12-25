from dataclasses import dataclass
from typing import Final

from wiederholen.school import Language


@dataclass(frozen=True)
class Texts:
    greeting: str
    btn_start: str
    btn_topics: str
    btn_language: str
    all_done: str
    type_answer: str
    type_number_or_answer: str
    btn_options: str
    correct: str
    wrong: str
    btn_next: str
    btn_next_lesson: str
    lesson_finished: str
    streak_extended: str
    choose_language: str
    language_set: str
    choose_area: str
    choose_groups: str
    btn_groups: str
    more_groups: str
    group_added: str
    group_removed: str
    selected_groups: str
    last_group: str
    btn_more_topics: str


TEXTS: Final[dict[Language, Texts]] = {
    "ru": Texts(
        greeting=(
            "Hallo! 👋 Здесь короткие уроки немецкой грамматики."
            " Задание возвращается, когда вы начинаете его забывать,"
            " поэтому заниматься лучше понемногу каждый день."
        ),
        btn_start="Начать",
        btn_topics="Темы",
        btn_language="Язык",
        all_done="На сегодня всё повторено 🎉 Приходите завтра!",
        type_answer="✍️ Напишите ответ",
        type_number_or_answer="✍️ Напишите номер или ответ",
        btn_options="Варианты",
        correct="✅ Верно!",
        wrong="❌ Неверно. Правильно: *{answer}*",
        btn_next="Дальше",
        btn_next_lesson="Ещё урок",
        lesson_finished="🏁 Урок пройден: {correct} из {size}",
        streak_extended=" · 🔥 +1 день к серии",
        choose_language="🌐 На каком языке заниматься?",
        language_set="🌐 Вы занимаетесь на русском",
        choose_area="📚 Выберите раздел",
        choose_groups=(
            "📚 {area}. Нажмите на тему, чтобы добавить её в уроки или убрать."
        ),
        btn_groups="Темы",
        more_groups="Ещё темы →",
        group_added="✅ Тема «{group}» добавлена",
        group_removed="◻️ Тема «{group}» убрана",
        selected_groups="Выбрано тем: {count}",
        last_group="Это единственная выбранная тема. Сначала выберите другую.",
        btn_more_topics="Изменить ещё",
    ),
    "en": Texts(
        greeting=(
            "Hallo! 👋 Here you practice German grammar in short lessons."
            " An exercise comes back when you start to forget it,"
            " so a little practice every day works best."
        ),
        btn_start="Start",
        btn_topics="Topics",
        btn_language="Language",
        all_done="You've reviewed everything for today 🎉 Come back tomorrow!",
        type_answer="✍️ Type your answer",
        type_number_or_answer="✍️ Type the number or the answer",
        btn_options="Options",
        correct="✅ Correct!",
        wrong="❌ Wrong. Correct: *{answer}*",
        btn_next="Next",
        btn_next_lesson="One more lesson",
        lesson_finished="🏁 Lesson finished: {correct} of {size}",
        streak_extended=" · 🔥 +1 day to your streak",
        choose_language="🌐 Which language do you want to learn in?",
        language_set="🌐 You're learning in English",
        choose_area="📚 Choose a section",
        choose_groups="📚 {area}. Tap a topic to add it to your lessons or remove it.",
        btn_groups="Topics",
        more_groups="More topics →",
        group_added="✅ Added the topic “{group}”",
        group_removed="◻️ Removed the topic “{group}”",
        selected_groups="Topics selected: {count}",
        last_group="This is the only selected topic. Choose another one first.",
        btn_more_topics="Change more",
    ),
    "tr": Texts(
        greeting=(
            "Hallo! 👋 Burada Almanca dilbilgisini kısa derslerle çalışırsınız."
            " Bir alıştırma, onu unutmaya başladığınızda geri gelir."
            " Bu yüzden her gün biraz çalışmak en iyisidir."
        ),
        btn_start="Başla",
        btn_topics="Konular",
        btn_language="Dil",
        all_done="Bugünlük her şeyi tekrar ettiniz 🎉 Yarın görüşmek üzere!",
        type_answer="✍️ Cevabınızı yazın",
        type_number_or_answer="✍️ Numarayı veya cevabı yazın",
        btn_options="Seçenekler",
        correct="✅ Doğru!",
        wrong="❌ Yanlış. Doğrusu: *{answer}*",
        btn_next="Devam",
        btn_next_lesson="Bir ders daha",
        lesson_finished="🏁 Ders bitti: {size} sorudan {correct} doğru",
        streak_extended=" · 🔥 Seriye +1 gün",
        choose_language="🌐 Arayüz hangi dilde olsun?",
        language_set="🌐 Arayüz dili: Türkçe",
        choose_area="📚 Bir bölüm seçin",
        choose_groups=(
            "📚 {area}. Bir konuyu derslerinize eklemek veya çıkarmak için ona dokunun."
        ),
        btn_groups="Konular",
        more_groups="Diğer konular →",
        group_added="✅ «{group}» konusu eklendi",
        group_removed="◻️ «{group}» konusu çıkarıldı",
        selected_groups="Seçilen konu sayısı: {count}",
        last_group="Seçili tek konu bu. Önce başka bir konu seçin.",
        btn_more_topics="Başka değişiklik",
    ),
    "ar": Texts(
        greeting=(
            "Hallo! 👋 هنا تتدرّب على قواعد اللغة الألمانية في دروس قصيرة."
            " يعود التمرين إليك حين تبدأ بنسيانه،"
            " لذلك فالأفضل أن تتدرّب قليلًا كل يوم."
        ),
        btn_start="ابدأ",
        btn_topics="المواضيع",
        btn_language="اللغة",
        all_done="راجعت كل شيء لهذا اليوم 🎉 عُد غدًا!",
        type_answer="✍️ اكتب إجابتك",
        type_number_or_answer="✍️ اكتب الرقم أو الإجابة",
        btn_options="الخيارات",
        correct="✅ صحيح!",
        wrong="❌ خطأ. الصحيح: *{answer}*",
        btn_next="التالي",
        btn_next_lesson="درس آخر",
        lesson_finished="🏁 انتهى الدرس: {correct} من {size}",
        streak_extended=" · 🔥 يوم إضافي في سلسلتك",
        choose_language="🌐 بأي لغة تريد أن تكون الواجهة؟",
        language_set="🌐 لغة الواجهة: العربية",
        choose_area="📚 اختر قسمًا",
        choose_groups="📚 {area}. اضغط على موضوع لتضيفه إلى دروسك أو تزيله منها.",
        btn_groups="المواضيع",
        more_groups="مواضيع أخرى ←",
        group_added="✅ أُضيف موضوع «{group}»",
        group_removed="◻️ أُزيل موضوع «{group}»",
        selected_groups="عدد المواضيع المختارة: {count}",
        last_group="هذا هو الموضوع الوحيد المختار. اختر موضوعًا آخر أولًا.",
        btn_more_topics="تغيير آخر",
    ),
}
