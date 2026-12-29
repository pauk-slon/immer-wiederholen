import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, Literal, assert_never

from aiogram.types import User

from wiederholen.school import Course, Language, Streak

type _Unit = Literal["exercises", "words", "days"]
type _TimeUnit = Literal["minutes", "hours"]

# Arabic takes a full noun, see _AR_TIME_FORMS
_TIME_UNITS: Final[dict[Language, tuple[str, str]]] = {
    "ru": ("мин", "ч"),
    "en": ("min", "h"),
    "tr": ("dk", "saat"),
}
_RU_UNIT_FORMS: Final[dict[_Unit, tuple[str, str, str]]] = {
    "exercises": ("задание", "задания", "заданий"),
    "words": ("слово", "слова", "слов"),
    "days": ("день", "дня", "дней"),
}
_EN_UNIT_FORMS: Final[dict[_Unit, tuple[str, str]]] = {
    "exercises": ("exercise", "exercises"),
    "words": ("word", "words"),
    "days": ("day", "days"),
}
# After a number, a Turkish noun stays singular: "3 kelime"
_TR_UNITS: Final[dict[_Unit, str]] = {
    "exercises": "alıştırma",
    "words": "kelime",
    "days": "gün",
}
# One of five forms, by the rule of _ar_plural(). For 1 and 2 an Arabic noun
# goes without the number ("يومان", two days)
_AR_UNIT_FORMS: Final[dict[_Unit, tuple[str, str, str, str, str]]] = {
    "exercises": ("تمرين واحد", "تمرينان", "{n} تمارين", "{n} تمرينًا", "{n} تمرين"),
    "words": ("كلمة واحدة", "كلمتان", "{n} كلمات", "{n} كلمة", "{n} كلمة"),
    "days": ("يوم واحد", "يومان", "{n} أيام", "{n} يومًا", "{n} يوم"),
}
# Every text puts a time after "بعد", so 1 has no number and 2 is the dual in
# the genitive ("بعد ساعتين")
_AR_TIME_FORMS: Final[dict[_TimeUnit, tuple[str, str, str, str, str]]] = {
    "minutes": ("دقيقة", "دقيقتين", "{n} دقائق", "{n} دقيقة", "{n} دقيقة"),
    "hours": ("ساعة", "ساعتين", "{n} ساعات", "{n} ساعة", "{n} ساعة"),
}


def _ru_plural(n: int, one: str, few: str, many: str) -> str:
    n_100 = n % 100
    if 11 <= n_100 <= 14:
        return many
    n_10 = n % 10
    if n_10 == 1:
        return one
    if 2 <= n_10 <= 4:
        return few
    return many


def _ar_plural(n: int, forms: tuple[str, str, str, str, str]) -> str:
    # The CLDR rule: 1, 2, 3–10 (plural), 11–99 (singular in the accusative),
    # the rest (singular in the genitive). With the last two digits, so 103
    # takes the form of 3. 0 takes the last form ("0 تمرين")
    one, two, few, many, other = forms
    n_100 = n % 100
    if n == 1:
        form = one
    elif n == 2:
        form = two
    elif 3 <= n_100 <= 10:
        form = few
    elif 11 <= n_100 <= 99:
        form = many
    else:
        form = other
    return form.format(n=n)


def format_count(n: int, unit: _Unit, language: Language) -> str:
    match language:
        case "ru":
            one, few, many = _RU_UNIT_FORMS[unit]
            word = _ru_plural(n, one, few, many)
        case "en":
            singular, plural = _EN_UNIT_FORMS[unit]
            word = singular if n == 1 else plural
        case "tr":
            word = _TR_UNITS[unit]
        case "ar":
            # The form has the number in it, or none for 1 and 2
            return _ar_plural(n, _AR_UNIT_FORMS[unit])
        case _:
            assert_never(language)
    return f"{n} {word}"


def format_duration(n: int, unit: _TimeUnit, language: Language) -> str:
    if language == "ar":
        return _ar_plural(n, _AR_TIME_FORMS[unit])
    minutes_unit, hours_unit = _TIME_UNITS[language]
    return f"{n} {minutes_unit if unit == 'minutes' else hours_unit}"


def format_wait(seconds: float, language: Language) -> str:
    """A wait in minutes under two hours, in hours otherwise, rounded up, so
    that the learner never comes too early. Whole hours would round 61 minutes
    up to 2 h."""
    minutes = max(1, math.ceil(seconds / 60))
    if minutes < 120:
        return format_duration(minutes, "minutes", language)
    return format_duration(math.ceil(seconds / 3600), "hours", language)


# A choice of one option and a choice of several look different
def radio_option(text: str, selected: bool) -> str:
    return f"{'●' if selected else '○'} {text}"


def checkbox_option(text: str, checked: bool) -> str:
    return f"{'✅' if checked else '⬜'} {text}"


@dataclass(frozen=True)
class Locale:
    start: str
    # A result starts with a mark instead of a verdict line. The marks differ
    # in shape, not only in color, for learners who don't see colors
    correct_mark: str
    wrong_mark: str
    # Something the learner couldn't know yet: a wrong first answer to a
    # pair, or "I don't know" in a lesson recall
    learn_mark: str
    correct: str
    wrong: str
    # Above the correct order on a word-order card
    wrong_order: str
    # A task to write a sentence has ✍️ and the instruction above the text, as
    # in lesson_recall_sentence
    recall_prompt: str
    recall_wrong: str
    # After a mistake of only extra letters: the learner's text with them
    # struck through, then the answer
    wrong_extra_letters: str
    cmd_start: str
    cmd_wiederholen: str
    btn_recall: str
    btn_recall_retry: str
    btn_recall_skip: str
    btn_study_more: str
    cmd_language: str
    cmd_progress: str
    cmd_reset: str
    cmd_topics: str
    topics_prompt: str
    topics_unavailable: str
    btn_topics_done: str
    btn_topics_area: str
    # A toast when the learner unchecks the last topic group
    topics_keep_one: str
    topics_keep_one_area: str
    topics_selected: str
    topics_selected_area: str
    topics_all_selected: str
    # After the greeting, when a link selected topic groups (#345)
    topics_change_hint: str
    cmd_lesson: str
    lesson_size_prompt: str
    lesson_size_set: str
    cmd_reminders: str
    reminders_prompt: str
    btn_remind_after: str
    btn_reminders_off: str
    reminders_set: str
    reminders_off: str
    reset_confirm_prompt: str
    reset_confirm_button: str
    reset_cancel_button: str
    reset_done: str
    reset_cancelled: str
    reminder_text: str
    reminder_streak_text: str
    reminder_comeback_text: str
    reminder_turn_off_hint: str
    # The "Next exercise" button outside the result of an answer, where it
    # can show the waiting exercise again
    btn_continue: str
    # The "Next exercise" button where the learner has nothing to continue:
    # after the greeting of a new chat, after a reset and in a reminder
    btn_start: str
    # The "Next exercise" button in the reply to a started snooze, for a
    # learner who changes their mind
    btn_start_now: str
    # The button that snoozes a reminder
    btn_snooze: str
    # After a tap that started a snooze
    reminder_snoozed: str
    # After a tap on "Remind me later" when the learner already practiced
    reminder_snooze_not_started: str
    progress_title: str
    progress_today: str
    progress_levels_title: str
    progress_not_started: str
    progress_few_answers: str
    nothing_due_text: str
    # Nothing is due, but new words wait over the daily limit
    daily_limit_text: str
    unexpected_message: str
    streak_text: str
    # Under the streak line, only for a streak with practice of 1 or more days
    practice_streak_text: str
    # Last in the summary of a lesson with practice, right above its buttons
    lesson_recall_offer: str
    # In its place, when a skip can reset the streak with practice
    lesson_recall_offer_keeps_streak: str
    # In the summary of a lesson that gets no practice because of the daily limit
    lesson_recall_limit_text: str
    # After a lesson, the text of the "Next exercise" button
    btn_next_lesson: str
    btn_lesson_recall_start: str
    btn_next_sentence: str
    grammar_class_hint: str
    language_prompt: str
    language_set: str
    language_offer: str
    btn_language_offer: str
    lesson_recall_sentence: str
    btn_lesson_recall_dont_know: str
    btn_lesson_recall_skip: str
    lesson_recall_reference: str
    lesson_recall_correction_mark: str
    lesson_recall_correction: str
    lesson_recall_completion: str
    lesson_recall_wait: str
    lesson_recall_generation_failed: str
    lesson_recall_check_failed: str
    lesson_recall_too_long: str
    btn_lesson_recall_resend: str


# The texts address the learner as "вы", in lower case as usual in an
# interface. A button that names an action uses the infinitive ("Попробовать
# ещё раз"). A button that leads to another part of the lesson names it with
# a noun ("Следующий урок", "Практика")
#
# The Turkish texts address the learner as "siz", and a button uses the bare
# imperative ("Tekrar dene"), as usual in a Turkish interface. "Türkçe
# çalışmak" reads as learning Turkish, so the language texts say "arayüz"
#
# The Arabic texts are in Modern Standard Arabic and address the learner in
# the masculine singular, the usual generic form of an Arabic interface. Most
# buttons that name an action use the verbal noun ("إعادة المحاولة"), as
# Arabic interfaces do. "Remind me later" keeps the first person
# ("ذكّرني لاحقًا"), as Arabic apps write it. The language texts say
# "الواجهة" (interface), for the same reason as the Turkish ones. Numbers are
# Western digits, like the numbers in the German exercises
#
# Words for what the code calls:
# | code          | ru       | en       | tr        | ar      |
# | exercise      | задание  | exercise | alıştırma | تمرين   |
# | lesson        | урок     | lesson   | ders      | درس     |
# | lesson recall | практика | practice | pratik    | ممارسة  |
# A recall has no noun, only the verb on its button
# A sentence of a lesson recall is an exercise too ("Следующее задание")
RU: Final = Locale(
    start="Привет! Я буду давать вам короткие задания и возвращаться к ним, пока вы их не запомните.",
    correct_mark="✅",
    wrong_mark="❌",
    learn_mark="💡",
    correct="Правильно!",
    wrong="Правильный ответ: {answer}",
    wrong_order="Правильный порядок:",
    recall_prompt="✍️ Напишите фразу целиком:\n{recall}",
    recall_wrong="Правильный ответ:\n{answer}",
    wrong_extra_letters="{mistake} → {answer}",
    cmd_start="Начать",
    cmd_wiederholen="Следующее задание",
    btn_recall="Закрепить",
    btn_recall_retry="Попробовать ещё раз",
    btn_recall_skip="Пропустить",
    btn_study_more="Ещё урок",
    cmd_language="Сменить язык",
    cmd_progress="Прогресс",
    cmd_reset="Сбросить прогресс",
    cmd_topics="Выбрать темы",
    topics_prompt="Выберите темы для заданий.",
    topics_unavailable="Выбор тем пока недоступен",
    btn_topics_done="Готово",
    btn_topics_area="{title}: все темы",
    topics_keep_one="Нужна хотя бы одна тема",
    topics_keep_one_area="Сначала отметьте тему из другой области",
    topics_selected="✅ Темы: {topics}",
    topics_selected_area="{title} (все темы)",
    topics_all_selected="✅ Задания будут по всем темам",
    topics_change_hint="Выбрать другие темы: /topics",
    cmd_lesson="Размер урока",
    lesson_size_prompt="Сколько заданий давать в одном уроке?",
    lesson_size_set="✅ В уроке будет {count}, начиная со следующего урока",
    cmd_reminders="Напоминания",
    reminders_prompt="Через сколько после последнего занятия напомнить позаниматься?",
    btn_remind_after="{hours}",
    btn_reminders_off="Не напоминать",
    reminders_set="🔔 Напомню через {hours} после последнего занятия",
    reminders_off="🔕 Напоминания выключены",
    reset_confirm_prompt="Сбросить прогресс по всем словам? Серия и настройки останутся. Это действие нельзя отменить.",
    reset_confirm_button="Да, сбросить",
    reset_cancel_button="Отмена",
    reset_done="✅ Прогресс сброшен",
    reset_cancelled="Отменено",
    reminder_text="👋 Позанимаемся? Займёт всего несколько минут",
    reminder_streak_text="🔥 Серия: {days}. Прервётся через {hours}",
    reminder_comeback_text="👋 Давно не виделись! Позанимаемся? Займёт всего несколько минут",
    reminder_turn_off_hint="Если напоминания мешают, их можно выключить: /reminders",
    btn_continue="Продолжить",
    btn_start="Начать",
    btn_start_now="Начать сейчас",
    btn_snooze="Напомнить позже",
    reminder_snoozed="⏰ Хорошо, напомню через час",
    reminder_snooze_not_started="👍 Вы уже занимались",
    progress_title="📊 Ваш прогресс",
    progress_today="📝 Сегодня ответов: {answered_count} (верно: {correct_today})",
    progress_levels_title="🎓 Оценки (из 100)",
    progress_not_started="заданий по теме ещё не было",
    progress_few_answers="мало ответов, чтобы оценить",
    nothing_due_text="🎉 На сегодня всё! Загляните завтра.",
    daily_limit_text="🎉 На сегодня всё!",
    unexpected_message=(
        "Я не отвечаю на сообщения, только даю задания и проверяю ответы. "
        "Нажмите кнопку, чтобы продолжить."
    ),
    streak_text="🔥 Серия: {days}",
    practice_streak_text="💪 Серия с практикой: {days}",
    lesson_recall_offer="💪 Теперь попробуйте применить пройденное на практике",
    lesson_recall_offer_keeps_streak=(
        "💪 Теперь попробуйте применить пройденное на практике."
        " Она продолжит серию с практикой"
    ),
    lesson_recall_limit_text="⏳ Практика снова будет доступна через {wait}",
    btn_next_lesson="Следующий урок",
    btn_lesson_recall_start="Начать",
    btn_next_sentence="Следующее задание",
    grammar_class_hint="Так же, как у {word}",
    language_prompt="🌐 На каком языке заниматься?",
    language_set="🌐 Вы занимаетесь на русском",
    language_offer="🌐 Можно заниматься и на русском",
    btn_language_offer="Заниматься на русском",
    lesson_recall_sentence="{position}/{size} ✍️ Переведите:\n{text}",
    btn_lesson_recall_dont_know="Не знаю",
    btn_lesson_recall_skip="Пропустить",
    lesson_recall_reference="Вариант перевода:\n{reference}",
    lesson_recall_correction_mark="✏️",
    lesson_recall_correction="Ваш вариант с исправлениями:\n{correction}",
    lesson_recall_completion="Можно добавить:\n{completion}",
    lesson_recall_wait="⏳ Секунду, я ещё думаю…",
    lesson_recall_generation_failed="⚠️ Не получилось подготовить фразы для перевода.",
    lesson_recall_check_failed="⚠️ Не получилось проверить перевод.",
    lesson_recall_too_long="⚠️ Перевод слишком длинный: не больше {limit} символов.",
    btn_lesson_recall_resend="Проверить ещё раз",
)

EN: Final = Locale(
    start="Hi! I'll give you short exercises and bring them back until you remember them.",
    correct_mark="✅",
    wrong_mark="❌",
    learn_mark="💡",
    correct="Correct!",
    wrong="The correct answer is: {answer}",
    wrong_order="The correct order is:",
    recall_prompt="✍️ Type the whole sentence:\n{recall}",
    recall_wrong="The correct answer is:\n{answer}",
    wrong_extra_letters="{mistake} → {answer}",
    cmd_start="Start",
    cmd_wiederholen="Next exercise",
    btn_recall="Drill",
    btn_recall_retry="Try again",
    btn_recall_skip="Skip",
    btn_study_more="One more lesson",
    cmd_language="Change language",
    cmd_progress="Progress",
    cmd_reset="Reset progress",
    cmd_topics="Choose topics",
    topics_prompt="Choose topics for your exercises.",
    topics_unavailable="Choosing topics isn't available yet",
    btn_topics_done="Done",
    btn_topics_area="{title}: all topics",
    topics_keep_one="Keep at least one topic",
    topics_keep_one_area="First check a topic from another area",
    topics_selected="✅ Topics: {topics}",
    topics_selected_area="{title} (all topics)",
    topics_all_selected="✅ Exercises will cover all topics",
    topics_change_hint="Choose other topics: /topics",
    cmd_lesson="Lesson size",
    lesson_size_prompt="How many exercises should a lesson have?",
    lesson_size_set="✅ Lessons will have {count}, starting with the next lesson",
    cmd_reminders="Reminders",
    reminders_prompt="How long after your last session should I remind you to practice?",
    btn_remind_after="{hours}",
    btn_reminders_off="Don't remind me",
    reminders_set="🔔 I'll remind you {hours} after your last session",
    reminders_off="🔕 Reminders are off",
    reset_confirm_prompt="Reset your progress on all words? Your streak and settings will stay. This can't be undone.",
    reset_confirm_button="Yes, reset",
    reset_cancel_button="Cancel",
    reset_done="✅ Progress has been reset",
    reset_cancelled="Cancelled",
    reminder_text="👋 Shall we study? It only takes a few minutes",
    reminder_streak_text="🔥 Streak: {days}. It ends in {hours}",
    reminder_comeback_text="👋 It's been a while! Shall we study? It only takes a few minutes",
    reminder_turn_off_hint="If reminders bother you, you can turn them off: /reminders",
    btn_continue="Continue",
    btn_start="Start",
    btn_start_now="Start now",
    btn_snooze="Remind me later",
    reminder_snoozed="⏰ OK, I'll remind you in an hour",
    reminder_snooze_not_started="👍 You've already practiced",
    progress_title="📊 Your progress",
    progress_today="📝 Answered today: {answered_count} (correct: {correct_today})",
    progress_levels_title="🎓 Scores (out of 100)",
    progress_not_started="no exercises in this topic yet",
    progress_few_answers="too few answers to assess",
    nothing_due_text="🎉 That's all for today! Come back tomorrow.",
    daily_limit_text="🎉 That's all for today!",
    unexpected_message=(
        "I don't answer messages, I only give exercises and check your answers. "
        "Tap the button to continue."
    ),
    streak_text="🔥 Streak: {days}",
    practice_streak_text="💪 Streak with practice: {days}",
    lesson_recall_offer="💪 Now try putting what you've learned into practice",
    lesson_recall_offer_keeps_streak=(
        "💪 Now try putting what you've learned into practice."
        " It keeps your streak with practice going"
    ),
    lesson_recall_limit_text="⏳ Practice will be available again in {wait}",
    btn_next_lesson="Next lesson",
    btn_lesson_recall_start="Start",
    btn_next_sentence="Next exercise",
    grammar_class_hint="Same as for {word}",
    language_prompt="🌐 Which language do you want to learn in?",
    language_set="🌐 You're learning in English",
    language_offer="🌐 You can also learn in English",
    btn_language_offer="Learn in English",
    lesson_recall_sentence="{position}/{size} ✍️ Translate:\n{text}",
    btn_lesson_recall_dont_know="I don't know",
    btn_lesson_recall_skip="Skip",
    lesson_recall_reference="A possible translation:\n{reference}",
    lesson_recall_correction_mark="✏️",
    lesson_recall_correction="Your translation, corrected:\n{correction}",
    lesson_recall_completion="You could add:\n{completion}",
    lesson_recall_wait="⏳ One moment, I'm still thinking…",
    lesson_recall_generation_failed="⚠️ Couldn't prepare the sentences to translate.",
    lesson_recall_check_failed="⚠️ Couldn't check the translation.",
    lesson_recall_too_long="⚠️ The translation is too long: {limit} characters at most.",
    btn_lesson_recall_resend="Check again",
)

TR: Final = Locale(
    start="Merhaba! Size kısa alıştırmalar vereceğim ve aklınızda kalana kadar tekrar soracağım.",
    correct_mark="✅",
    wrong_mark="❌",
    learn_mark="💡",
    correct="Doğru!",
    wrong="Doğru cevap: {answer}",
    wrong_order="Doğru sıra:",
    recall_prompt="✍️ Cümlenin tamamını yazın:\n{recall}",
    recall_wrong="Doğru cevap:\n{answer}",
    wrong_extra_letters="{mistake} → {answer}",
    cmd_start="Başla",
    cmd_wiederholen="Sonraki alıştırma",
    btn_recall="Pekiştir",
    btn_recall_retry="Tekrar dene",
    btn_recall_skip="Atla",
    btn_study_more="Bir ders daha",
    cmd_language="Dili değiştir",
    cmd_progress="İlerleme",
    cmd_reset="İlerlemeyi sıfırla",
    cmd_topics="Konuları seç",
    topics_prompt="Alıştırmalar için konuları seçin.",
    topics_unavailable="Konu seçimi henüz kullanılamıyor",
    btn_topics_done="Tamam",
    btn_topics_area="{title}: tüm konular",
    topics_keep_one="En az bir konu seçili kalmalı",
    topics_keep_one_area="Önce başka bir alandan bir konu seçin",
    topics_selected="✅ Konular: {topics}",
    topics_selected_area="{title} (tüm konular)",
    topics_all_selected="✅ Alıştırmalar tüm konulardan olacak",
    topics_change_hint="Başka konular seçmek için: /topics",
    cmd_lesson="Ders uzunluğu",
    lesson_size_prompt="Bir derste kaç alıştırma olsun?",
    lesson_size_set="✅ Bir sonraki dersten itibaren derslerde {count} olacak",
    cmd_reminders="Hatırlatmalar",
    reminders_prompt="Son çalışmanızdan ne kadar sonra hatırlatayım?",
    btn_remind_after="{hours}",
    btn_reminders_off="Hatırlatmaları kapat",
    reminders_set="🔔 Son çalışmanızdan {hours} sonra hatırlatacağım",
    reminders_off="🔕 Hatırlatmalar kapalı",
    reset_confirm_prompt="Tüm kelimelerdeki ilerlemeniz sıfırlansın mı? Seriniz ve ayarlarınız korunur. Bu işlem geri alınamaz.",
    reset_confirm_button="Evet, sıfırla",
    reset_cancel_button="İptal",
    reset_done="✅ İlerleme sıfırlandı",
    reset_cancelled="İptal edildi",
    reminder_text="👋 Biraz çalışalım mı? Sadece birkaç dakika sürer",
    reminder_streak_text="🔥 Seri: {days}. {hours} içinde sona erecek",
    reminder_comeback_text="👋 Uzun zaman oldu! Biraz çalışalım mı? Sadece birkaç dakika sürer",
    reminder_turn_off_hint="Hatırlatmalar rahatsız ediyorsa kapatabilirsiniz: /reminders",
    btn_continue="Devam et",
    btn_start="Başla",
    btn_start_now="Şimdi başla",
    btn_snooze="Daha sonra hatırlat",
    reminder_snoozed="⏰ Tamam, bir saat sonra hatırlatacağım",
    reminder_snooze_not_started="👍 Zaten çalıştınız",
    progress_title="📊 İlerlemeniz",
    progress_today="📝 Bugünkü cevaplar: {answered_count} (doğru: {correct_today})",
    progress_levels_title="🎓 Puanlar (100 üzerinden)",
    progress_not_started="bu konuda henüz alıştırma yok",
    progress_few_answers="henüz yeterli cevap yok",
    nothing_due_text="🎉 Bugünlük bu kadar! Yarın görüşmek üzere!",
    daily_limit_text="🎉 Bugünlük bu kadar!",
    unexpected_message=(
        "Mesajlara cevap vermiyorum, sadece alıştırma veriyor ve cevapları "
        "kontrol ediyorum. Devam etmek için düğmeye dokunun."
    ),
    streak_text="🔥 Seri: {days}",
    practice_streak_text="💪 Pratik serisi: {days}",
    lesson_recall_offer="💪 Şimdi öğrendiklerinizi pratikte kullanmayı deneyin",
    lesson_recall_offer_keeps_streak=(
        "💪 Şimdi öğrendiklerinizi pratikte kullanmayı deneyin."
        " Pratik seriniz böylece devam eder"
    ),
    lesson_recall_limit_text="⏳ Pratik {wait} sonra yeniden açılacak",
    btn_next_lesson="Sonraki ders",
    btn_lesson_recall_start="Başla",
    btn_next_sentence="Sonraki alıştırma",
    grammar_class_hint="{word} gibi",
    language_prompt="🌐 Arayüz hangi dilde olsun?",
    language_set="🌐 Arayüz dili: Türkçe",
    language_offer="🌐 Türkçe arayüzü de kullanabilirsiniz",
    btn_language_offer="Türkçeye geç",
    lesson_recall_sentence="{position}/{size} ✍️ Çevirin:\n{text}",
    btn_lesson_recall_dont_know="Bilmiyorum",
    btn_lesson_recall_skip="Atla",
    lesson_recall_reference="Olası bir çeviri:\n{reference}",
    lesson_recall_correction_mark="✏️",
    lesson_recall_correction="Düzeltilmiş çeviriniz:\n{correction}",
    lesson_recall_completion="Şunu da ekleyebilirsiniz:\n{completion}",
    lesson_recall_wait="⏳ Bir saniye, hâlâ düşünüyorum…",
    lesson_recall_generation_failed="⚠️ Çevrilecek cümleler hazırlanamadı.",
    lesson_recall_check_failed="⚠️ Çeviri kontrol edilemedi.",
    lesson_recall_too_long="⚠️ Çeviri çok uzun: en fazla {limit} karakter olabilir.",
    btn_lesson_recall_resend="Tekrar kontrol et",
)

AR: Final = Locale(
    start="مرحبًا! سأقدم لك تمارين قصيرة، وسأعيدها عليك حتى ترسخ في ذاكرتك.",
    correct_mark="✅",
    wrong_mark="❌",
    learn_mark="💡",
    correct="صحيح!",
    wrong="الإجابة الصحيحة: {answer}",
    wrong_order="الترتيب الصحيح:",
    recall_prompt="✍️ اكتب الجملة كاملة:\n{recall}",
    recall_wrong="الإجابة الصحيحة:\n{answer}",
    wrong_extra_letters="{mistake} → {answer}",
    cmd_start="البدء",
    cmd_wiederholen="التمرين التالي",
    btn_recall="تدريب إضافي",
    btn_recall_retry="إعادة المحاولة",
    btn_recall_skip="تخطي",
    btn_study_more="درس آخر",
    cmd_language="تغيير اللغة",
    cmd_progress="التقدم",
    cmd_reset="مسح التقدم",
    cmd_topics="اختيار المواضيع",
    topics_prompt="اختر مواضيع التمارين.",
    topics_unavailable="اختيار المواضيع غير متاح بعد",
    btn_topics_done="تم",
    btn_topics_area="{title}: كل المواضيع",
    topics_keep_one="يجب أن يبقى موضوع واحد على الأقل",
    topics_keep_one_area="اختر أولًا موضوعًا من مجال آخر",
    topics_selected="✅ المواضيع: {topics}",
    topics_selected_area="{title} (كل المواضيع)",
    topics_all_selected="✅ ستكون التمارين من كل المواضيع",
    topics_change_hint="لاختيار مواضيع أخرى: /topics",
    cmd_lesson="طول الدرس",
    lesson_size_prompt="كم تمرينًا تريد في الدرس الواحد؟",
    lesson_size_set="✅ سيضم كل درس {count}، بدءًا من الدرس التالي",
    cmd_reminders="التذكيرات",
    reminders_prompt="بعد كم ساعة من آخر جلسة أذكّرك بالتمرن؟",
    btn_remind_after="{hours}",
    btn_reminders_off="بدون تذكيرات",
    reminders_set="🔔 سأذكّرك بعد {hours} من آخر جلسة",
    reminders_off="🔕 تم إيقاف التذكيرات",
    reset_confirm_prompt="هل تريد مسح تقدمك في كل الكلمات؟ ستبقى السلسلة والإعدادات كما هي. لا يمكن التراجع عن هذا الإجراء.",
    reset_confirm_button="نعم، امسحه",
    reset_cancel_button="إلغاء",
    reset_done="✅ تم مسح التقدم",
    reset_cancelled="تم الإلغاء",
    reminder_text="👋 هل نتمرن قليلًا؟ لن يستغرق ذلك سوى بضع دقائق",
    reminder_streak_text="🔥 السلسلة: {days}. ستنقطع بعد {hours}",
    reminder_comeback_text="👋 مضى وقت طويل! هل نتمرن قليلًا؟ لن يستغرق ذلك سوى بضع دقائق",
    reminder_turn_off_hint="إذا كانت التذكيرات تزعجك، يمكنك إيقافها: /reminders",
    btn_continue="متابعة",
    btn_start="بدء",
    btn_start_now="بدء الآن",
    btn_snooze="ذكّرني لاحقًا",
    reminder_snoozed="⏰ حسنًا، سأذكّرك بعد ساعة",
    reminder_snooze_not_started="👍 لقد تمرنت اليوم بالفعل",
    progress_title="📊 تقدمك",
    progress_today="📝 إجابات اليوم: {answered_count} (منها {correct_today} صحيحة)",
    progress_levels_title="🎓 درجاتك (من 100)",
    progress_not_started="لم تتمرن على هذا الموضوع بعد",
    progress_few_answers="الإجابات غير كافية للتقييم",
    nothing_due_text="🎉 هذا كل شيء لليوم! نلتقي غدًا.",
    daily_limit_text="🎉 هذا كل شيء لليوم!",
    unexpected_message=(
        "لا أرد على الرسائل، فأنا أقدم التمارين وأتحقق من الإجابات فحسب. "
        "اضغط على الزر للمتابعة."
    ),
    streak_text="🔥 السلسلة: {days}",
    practice_streak_text="💪 سلسلة الممارسة: {days}",
    lesson_recall_offer="💪 والآن حاول أن تمارس ما تعلمته",
    lesson_recall_offer_keeps_streak=(
        "💪 والآن حاول أن تمارس ما تعلمته. هكذا تستمر سلسلة الممارسة"
    ),
    lesson_recall_limit_text="⏳ ستتاح الممارسة مجددًا بعد {wait}",
    btn_next_lesson="الدرس التالي",
    btn_lesson_recall_start="البدء",
    btn_next_sentence="التمرين التالي",
    grammar_class_hint="مثل {word}",
    language_prompt="🌐 بأي لغة تريد أن تكون الواجهة؟",
    language_set="🌐 لغة الواجهة: العربية",
    language_offer="🌐 يمكنك أيضًا استخدام الواجهة بالعربية",
    btn_language_offer="التبديل إلى العربية",
    lesson_recall_sentence="{position}/{size} ✍️ ترجم:\n{text}",
    btn_lesson_recall_dont_know="لا أعرف",
    btn_lesson_recall_skip="تخطي",
    lesson_recall_reference="إحدى الترجمات الممكنة:\n{reference}",
    lesson_recall_correction_mark="✏️",
    lesson_recall_correction="ترجمتك بعد التصحيح:\n{correction}",
    lesson_recall_completion="يمكنك أن تضيف:\n{completion}",
    lesson_recall_wait="⏳ لحظة، ما زلت أفكر…",
    lesson_recall_generation_failed="⚠️ تعذر تجهيز الجمل للترجمة.",
    lesson_recall_check_failed="⚠️ تعذر التحقق من الترجمة.",
    # Without a noun after {limit}, which would change its form
    lesson_recall_too_long="⚠️ الترجمة طويلة جدًا: الحد الأقصى لعدد الأحرف هو {limit}.",
    btn_lesson_recall_resend="إعادة التحقق",
)

LOCALES: Final[dict[Language, Locale]] = {"ru": RU, "en": EN, "tr": TR, "ar": AR}
# Each in its own language, for the /language menu
LANGUAGE_NAMES: Final[dict[Language, str]] = {
    "ru": "Русский",
    "en": "English",
    "tr": "Türkçe",
    "ar": "العربية",
}


def format_practice_streak_line(practice_days: int, language: Language) -> str | None:
    # A streak with practice of 0 would read as a reproach, so it isn't shown
    if practice_days < 1:
        return None
    return LOCALES[language].practice_streak_text.format(
        days=format_count(practice_days, "days", language)
    )


def append_streak_line(
    text: str, streak: Streak | None, language: Language, line: str
) -> str:
    lines = format_streak_lines(streak, language, line)
    return f"{text}\n\n" + "\n".join(lines) if lines else text


def format_streak_lines(
    streak: Streak | None, language: Language, line: str
) -> list[str]:
    # line is streak_text or reminder_streak_text. Without a streak, the
    # message has no streak line at all
    if streak is None:
        return []
    # Rounded up, and at least 1, so the last hour reads "1 h" and not "0 h",
    # even if breaks_at passed after streak() was read
    hours = max(
        math.ceil((streak.breaks_at - datetime.now(UTC)).total_seconds() / 3600), 1
    )
    days = format_count(streak.days, "days", language)
    lines = [line.format(days=days, hours=format_duration(hours, "hours", language))]
    if (
        practice_line := format_practice_streak_line(streak.practice_days, language)
    ) is not None:
        lines.append(practice_line)
    return lines


def get_language_code(user: User | None) -> str | None:
    # The IETF tag of the user's Telegram app, such as "de-at", in lower case.
    # Telegram doesn't always send it, and a client can send any text
    code = (user.language_code or "").lower() if user is not None else ""
    return code if re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{1,8}){0,3}", code) else None


def find_language(code: object, languages: Sequence[Language]) -> Language | None:
    # languages are the course's, so a language of the bot that the course
    # doesn't have isn't found
    return next((language for language in languages if language == code), None)


def get_language(state: dict[str, Any], course: Course) -> Language:
    # Only older chats have no stored language. A stored language that the
    # course doesn't have stays stored, so the learner gets it back if the
    # course adds it
    language = find_language(state.get("language"), course.languages)
    return language if language is not None else course.default_language
