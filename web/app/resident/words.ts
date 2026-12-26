export type Lang = "en" | "hi" | "ar";

/** Draft Hindi and Arabic: a fluent speaker must check them before real use. */
export const WORDS = {
  en: {
    hello: "Your housing plan", now: "You sleep at", flat: "flat", noBed: "You have no bed tonight. Staff have been told.",
    wait: "There is no offer for you yet. You don't need to do anything.",
    leave: "Move to {to}", temporary: "Stay at {to} for a while", return: "Go back to {to}", other_flat: "Move to {to}", room: "Change room inside {to}",
    on: "On {day}", until: "until {day}", rent: "Rent a month", trip: "Trip to work", min: "min", nowIs: "now",
    ask: "Is this all right for you?", free: "You can say no. Nothing happens without your yes.",
    yes: "Yes, I agree", notThis: "No, not this one", noMove: "No, I don't want to move at all", thanks: "You said yes. If the plan changes, we'll ask you again.",
    chat: "Ask a question", chatHint: "This is an AI assistant. Tell it what you can pay, or why an offer doesn't suit you. It can also pass your question to a person.",
    write: "Write a message", send: "Send", thinking: "Writing a reply…", person: "A person has your question and will contact you.", saving: "Saving…",
  },
  hi: {
    hello: "आपके रहने की योजना", now: "आप अभी यहाँ सोते हैं:", flat: "फ्लैट", noBed: "आज रात आपके पास बिस्तर नहीं है। कर्मचारियों को बता दिया गया है।",
    wait: "अभी आपके लिए कोई प्रस्ताव नहीं है। आपको कुछ करने की ज़रूरत नहीं है।",
    leave: "{to} में जाएँ", temporary: "कुछ समय {to} में रहें", return: "{to} में वापस आएँ", other_flat: "{to} में जाएँ", room: "{to} में ही कमरा बदलें",
    on: "{day} को", until: "{day} तक", rent: "महीने का किराया", trip: "काम तक का सफ़र", min: "मिनट", nowIs: "अभी",
    ask: "क्या यह आपके लिए ठीक है?", free: "आप मना कर सकते हैं। आपकी हाँ के बिना कुछ नहीं होगा।",
    yes: "हाँ, मंज़ूर है", notThis: "नहीं, यह वाला नहीं", noMove: "नहीं, मैं कहीं नहीं जाना चाहता/चाहती", thanks: "आपने हाँ कहा है। योजना बदली तो हम फिर पूछेंगे।",
    chat: "सवाल पूछें", chatHint: "यह एक AI सहायक है। इसे बताएँ कि आप कितना किराया दे सकते हैं या प्रस्ताव क्यों ठीक नहीं है। यह आपका सवाल किसी व्यक्ति तक भी पहुँचा सकता है।",
    write: "संदेश लिखें", send: "भेजें", thinking: "जवाब लिखा जा रहा है…", person: "आपका सवाल एक व्यक्ति के पास है। वे आपसे संपर्क करेंगे।", saving: "सहेजा जा रहा है…",
  },
  ar: {
    hello: "خطة سكنك", now: "تنام الآن في:", flat: "الشقة", noBed: "ليس لديك سرير الليلة. تم إبلاغ الموظفين.",
    wait: "لا يوجد عرض لك حتى الآن. لا يلزمك فعل أي شيء.",
    leave: "الانتقال إلى {to}", temporary: "الإقامة مؤقتًا في {to}", return: "العودة إلى {to}", other_flat: "الانتقال إلى {to}", room: "تغيير الغرفة داخل {to}",
    on: "في {day}", until: "حتى {day}", rent: "الإيجار الشهري", trip: "الطريق إلى العمل", min: "دقيقة", nowIs: "الآن",
    ask: "هل يناسبك هذا؟", free: "يمكنك الرفض. لن يحدث شيء دون موافقتك.",
    yes: "نعم، أوافق", notThis: "لا، ليس هذا العرض", noMove: "لا، لا أريد الانتقال أبدًا", thanks: "لقد وافقت. إذا تغيّرت الخطة فسنسألك مرة أخرى.",
    chat: "اطرح سؤالًا", chatHint: "هذا مساعد ذكاء اصطناعي. أخبره بما يمكنك دفعه أو لماذا لا يناسبك العرض. ويمكنه أيضًا نقل سؤالك إلى شخص.",
    write: "اكتب رسالة", send: "إرسال", thinking: "جارٍ كتابة الرد…", person: "وصل سؤالك إلى شخص وسيتواصل معك.", saving: "جارٍ الحفظ…",
  },
} satisfies Record<Lang, Record<string, string>>;
