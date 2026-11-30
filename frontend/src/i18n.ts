import { createContext, useContext } from "react";

export type Lang = "en" | "hinglish" | "hi";

export const LANGS: { id: Lang; label: string; short: string }[] = [
  { id: "en", label: "English", short: "EN" },
  { id: "hinglish", label: "Hinglish", short: "Hinglish" },
  { id: "hi", label: "हिन्दी", short: "हिं" },
];

const STORAGE_KEY = "billbolo.lang";

export function isLang(value: unknown): value is Lang {
  return value === "en" || value === "hinglish" || value === "hi";
}

export function storedLang(): Lang | null {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return isLang(value) ? value : null;
  } catch {
    return null;
  }
}

export function storeLang(lang: Lang) {
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* private mode */
  }
}

/** Browser speech recognition and speech synthesis locale. */
export function speechLocale(lang: Lang): string {
  return lang === "en" ? "en-IN" : "hi-IN";
}

const en = {
  tagline: "Speak, and the bill is made",
  share: "Share",
  newBill: "New",
  loading: "Opening the bill…",
  appFailed: "The app didn't load",
  newBillFailed: "Couldn't start a new bill",
  tabBilling: "Billing",
  tabCatalogue: "Catalogue",
  tabHistory: "History",
  tabBillingSub: "Bill",
  tabCatalogueSub: "Items",
  tabHistorySub: "Past",
  sendBill: "Send bill",
  close: "Close",
  print: "Print",
  noVpa: "UPI VPA is not set",
  total: "TOTAL",
  totalWord: "Total",
  emptyBill: "Empty bill",
  oneItem: "1 item",
  nItems: (n: number) => `${n} items`,
  sayPrompt: "Say",
  example: "“two kilo atta, one Parle-G, three Amul milk”",
  exampleHint: "English, Hinglish or Hindi. If it's wrong, say “no, two milk”.",
  heard: "heard",
  remove: "Remove",
  whichOne: "Which one?",
  notInCatalogue: "Not in catalogue",
  priceLabel: "Price (GST included)",
  addToCatalogue: "Add to catalogue",
  placeholder: "Speak or type",
  send: "Send",
  listening: "Listening…",
  holdToSpeak: "Hold to speak",
  stop: "Stop",
  speak: "Speak",
  noBrowserMic: "This browser has no speech recognition. Type below instead.",
  micFailed: "The mic didn't work. You can type instead.",
  heardNothing: "Didn't hear anything. Please say it again.",
  micDenied: "Microphone permission was denied. Type instead.",
  didntGet: "Didn't understand that",
  addFailed: "Couldn't add it",
  removeFailed: "Couldn't remove it",
  saveFailed: "Couldn't save",
  sayAdded: "Added",
  sayAddedToCatalogue: "Added to the catalogue",
  newItem: "New item",
  genericError: "Something went wrong. Please try again.",
  // Catalogue
  catalogueFailed: "The catalogue didn't load",
  searchPlaceholder: "Atta, milk, soap…",
  edit: "Edit",
  name: "Name",
  hindiName: "Hindi name",
  aliases: "Aliases, comma separated",
  unit: "Unit",
  category: "Category",
  save: "Save",
  archive: "Remove from catalogue",
  filters: {
    all: "All",
    staples: "Staples",
    dairy: "Dairy",
    snacks: "Snacks",
    spices: "Spices",
    fresh: "Fresh",
    household: "Household",
    drinks: "Drinks",
    other: "Other",
  } as Record<string, string>,
  // History
  historyFailed: "History didn't load",
  noBills: "No bills yet",
  noBillsHint: "Speak your first bill. You can reopen it from here.",
  current: "Current",
  open: "Open",
  openFailed: "Couldn't open it",
  shareFailed: "Couldn't share it",
  // Receipt
  receiptKicker: "RECEIPT",
  gstNote: "Prices include GST. CGST and SGST are equal shares.",
  language: "Language",
};

export type Strings = typeof en;

const hinglish: Strings = {
  ...en,
  tagline: "Boliye, bill ban jayega",
  newBill: "Naya",
  loading: "Bill khul raha hai…",
  appFailed: "App nahi khula",
  newBillFailed: "Naya bill nahi bana",
  tabBillingSub: "बिल",
  tabCatalogueSub: "सामान",
  tabHistorySub: "पुराने",
  sendBill: "Bill bhejo",
  close: "Band",
  noVpa: "UPI VPA set nahi hai",
  total: "KUL",
  totalWord: "Kul",
  emptyBill: "Khali bill",
  oneItem: "1 cheez",
  nItems: (n: number) => `${n} cheezein`,
  sayPrompt: "Boliye",
  example: "“do kilo atta, ek Parle-G, teen Amul doodh”",
  exampleHint: "Hindi, English ya Hinglish. Galat ho to “nahi, do doodh” bol dena.",
  heard: "suna",
  remove: "Hatao",
  whichOne: "Kaunsa wala?",
  notInCatalogue: "Catalogue mein nahi",
  priceLabel: "Daam (GST included)",
  addToCatalogue: "Catalogue mein jodo",
  placeholder: "bol ke ya likh ke",
  send: "Bhejo",
  listening: "Sun raha hoon…",
  holdToSpeak: "Daba ke boliye",
  stop: "Ruko",
  speak: "Boliye",
  noBrowserMic: "Is browser mein mic nahi chalta. Neeche likh ke bhej do.",
  micFailed: "Mic nahi chala. Type kar sakte ho.",
  heardNothing: "Kuch suna nahi. Dobara boliye.",
  micDenied: "Mic ki ijazat nahi mili. Likh ke bhej do.",
  didntGet: "Samajh nahi aaya",
  addFailed: "Add nahi hua",
  removeFailed: "Hata nahi",
  saveFailed: "Save nahi hua",
  sayAdded: "Jod diya",
  sayAddedToCatalogue: "Catalogue mein jod diya",
  newItem: "Nayi cheez",
  genericError: "Kuch gadbad ho gayi. Dobara koshish karein.",
  catalogueFailed: "Catalogue nahi khula",
  searchPlaceholder: "Atta, doodh, sabun…",
  name: "Naam",
  hindiName: "Hindi naam",
  aliases: "Aliases, comma se",
  archive: "Catalogue se hatao",
  filters: {
    all: "Sab",
    staples: "Ration",
    dairy: "Dairy",
    snacks: "Snacks",
    spices: "Masale",
    fresh: "Sabzi",
    household: "Ghar",
    drinks: "Drinks",
    other: "Aur",
  },
  historyFailed: "History nahi khuli",
  noBills: "Abhi koi bill nahi",
  noBillsHint: "Pehla bill bol ke banao. Yahan se dobara khol sakte ho.",
  current: "Abhi",
  open: "Kholo",
  openFailed: "Khol nahi paye",
  shareFailed: "Share nahi hua",
  receiptKicker: "BILL",
  language: "Bhasha",
};

const hi: Strings = {
  ...en,
  tagline: "बोलिए, बिल बन जाएगा",
  share: "भेजें",
  newBill: "नया",
  loading: "बिल खुल रहा है…",
  appFailed: "ऐप नहीं खुला",
  newBillFailed: "नया बिल नहीं बना",
  tabBilling: "बिल",
  tabCatalogue: "सामान",
  tabHistory: "पुराने बिल",
  tabBillingSub: "Billing",
  tabCatalogueSub: "Catalogue",
  tabHistorySub: "History",
  sendBill: "बिल भेजो",
  close: "बंद",
  print: "प्रिंट",
  noVpa: "UPI VPA सेट नहीं है",
  total: "कुल",
  totalWord: "कुल",
  emptyBill: "खाली बिल",
  oneItem: "1 चीज़",
  nItems: (n: number) => `${n} चीज़ें`,
  sayPrompt: "बोलिए",
  example: "“दो किलो आटा, एक पारले-जी, तीन अमूल दूध”",
  exampleHint: "हिन्दी, English या Hinglish. गलत हो तो “नहीं, दो दूध” बोल दीजिए।",
  heard: "सुना",
  remove: "हटाओ",
  whichOne: "कौन सा वाला?",
  notInCatalogue: "कैटलॉग में नहीं",
  priceLabel: "दाम (GST सहित)",
  addToCatalogue: "कैटलॉग में जोड़ो",
  placeholder: "बोलकर या लिखकर",
  send: "भेजो",
  listening: "सुन रहा हूँ…",
  holdToSpeak: "दबाकर बोलिए",
  stop: "रुको",
  speak: "बोलिए",
  noBrowserMic: "इस ब्राउज़र में माइक नहीं चलता। नीचे लिखकर भेजें।",
  micFailed: "माइक नहीं चला। लिख सकते हैं।",
  heardNothing: "कुछ सुनाई नहीं दिया। दोबारा बोलिए।",
  micDenied: "माइक की इजाज़त नहीं मिली। लिखकर भेजें।",
  didntGet: "समझ नहीं आया",
  addFailed: "जोड़ नहीं पाए",
  removeFailed: "हटा नहीं पाए",
  saveFailed: "सेव नहीं हुआ",
  sayAdded: "जोड़ दिया",
  sayAddedToCatalogue: "कैटलॉग में जोड़ दिया",
  newItem: "नई चीज़",
  genericError: "कुछ गड़बड़ हो गई। दोबारा कोशिश करें।",
  catalogueFailed: "कैटलॉग नहीं खुला",
  searchPlaceholder: "आटा, दूध, साबुन…",
  edit: "बदलें",
  name: "नाम",
  hindiName: "हिन्दी नाम",
  aliases: "दूसरे नाम, कॉमा से",
  unit: "इकाई",
  category: "श्रेणी",
  save: "सेव करें",
  archive: "कैटलॉग से हटाओ",
  filters: {
    all: "सब",
    staples: "राशन",
    dairy: "डेयरी",
    snacks: "नाश्ता",
    spices: "मसाले",
    fresh: "सब्ज़ी",
    household: "घर",
    drinks: "पेय",
    other: "और",
  },
  historyFailed: "पुराने बिल नहीं खुले",
  noBills: "अभी कोई बिल नहीं",
  noBillsHint: "पहला बिल बोलकर बनाइए। यहाँ से दोबारा खोल सकते हैं।",
  current: "अभी",
  open: "खोलो",
  openFailed: "खोल नहीं पाए",
  shareFailed: "भेज नहीं पाए",
  receiptKicker: "बिल",
  gstNote: "दामों में GST शामिल है। CGST और SGST बराबर हिस्से हैं।",
  language: "भाषा",
};

export const STRINGS: Record<Lang, Strings> = { en, hinglish, hi };

export const LangContext = createContext<{ lang: Lang; t: Strings }>({ lang: "en", t: en });

export function useLang() {
  return useContext(LangContext);
}
