// Country -> currency code. Used for the searchable lists on the trip form.
const COUNTRIES = {
  'Afghanistan':'AFN','Albania':'ALL','Algeria':'DZD','Andorra':'EUR','Angola':'AOA','Argentina':'ARS','Armenia':'AMD',
  'Australia':'AUD','Austria':'EUR','Azerbaijan':'AZN','Bahamas':'BSD','Bahrain':'BHD','Bangladesh':'BDT','Barbados':'BBD',
  'Belarus':'BYN','Belgium':'EUR','Belize':'BZD','Benin':'XOF','Bermuda':'BMD','Bhutan':'BTN','Bolivia':'BOB',
  'Bosnia and Herzegovina':'BAM','Botswana':'BWP','Brazil':'BRL','Brunei':'BND','Bulgaria':'BGN','Burkina Faso':'XOF',
  'Burundi':'BIF','Cambodia':'KHR','Cameroon':'XAF','Canada':'CAD','Cape Verde':'CVE','Cayman Islands':'KYD',
  'Central African Republic':'XAF','Chad':'XAF','Chile':'CLP','China':'CNY','Colombia':'COP','Comoros':'KMF',
  'Congo (DRC)':'CDF','Congo (Republic)':'XAF','Costa Rica':'CRC','Croatia':'EUR','Cuba':'CUP','Cyprus':'EUR',
  'Czech Republic':'CZK','Denmark':'DKK','Djibouti':'DJF','Dominican Republic':'DOP','Ecuador':'USD','Egypt':'EGP',
  'El Salvador':'USD','Equatorial Guinea':'XAF','Eritrea':'ERN','Estonia':'EUR','Eswatini':'SZL','Ethiopia':'ETB',
  'Falkland Islands':'FKP','Fiji':'FJD','Finland':'EUR','France':'EUR','Gabon':'XAF','Gambia':'GMD','Georgia':'GEL',
  'Germany':'EUR','Ghana':'GHS','Gibraltar':'GIP','Greece':'EUR','Greenland':'DKK','Guatemala':'GTQ','Guinea':'GNF',
  'Guyana':'GYD','Haiti':'HTG','Honduras':'HNL','Hong Kong':'HKD','Hungary':'HUF','Iceland':'ISK','India':'INR',
  'Indonesia':'IDR','Iran':'IRR','Iraq':'IQD','Ireland':'EUR','Israel':'ILS','Italy':'EUR','Ivory Coast':'XOF',
  'Jamaica':'JMD','Japan':'JPY','Jordan':'JOD','Kazakhstan':'KZT','Kenya':'KES','Kosovo':'EUR','Kuwait':'KWD',
  'Kyrgyzstan':'KGS','Laos':'LAK','Latvia':'EUR','Lebanon':'LBP','Lesotho':'LSL','Liberia':'LRD','Libya':'LYD',
  'Liechtenstein':'CHF','Lithuania':'EUR','Luxembourg':'EUR','Macau':'MOP','Madagascar':'MGA','Malawi':'MWK',
  'Malaysia':'MYR','Maldives':'MVR','Mali':'XOF','Malta':'EUR','Mauritania':'MRU','Mauritius':'MUR','Mexico':'MXN',
  'Moldova':'MDL','Monaco':'EUR','Mongolia':'MNT','Montenegro':'EUR','Morocco':'MAD','Mozambique':'MZN','Myanmar':'MMK',
  'Namibia':'NAD','Nepal':'NPR','Netherlands':'EUR','New Zealand':'NZD','Nicaragua':'NIO','Niger':'XOF','Nigeria':'NGN',
  'North Macedonia':'MKD','Norway':'NOK','Oman':'OMR','Pakistan':'PKR','Panama':'PAB','Papua New Guinea':'PGK',
  'Paraguay':'PYG','Peru':'PEN','Philippines':'PHP','Poland':'PLN','Portugal':'EUR','Qatar':'QAR','Romania':'RON',
  'Russia':'RUB','Rwanda':'RWF','Saint Helena':'SHP','Saudi Arabia':'SAR','Senegal':'XOF','Serbia':'RSD',
  'Seychelles':'SCR','Sierra Leone':'SLE','Singapore':'SGD','Slovakia':'EUR','Slovenia':'EUR','Somalia':'SOS',
  'South Africa':'ZAR','South Korea':'KRW','South Sudan':'SSP','Spain':'EUR','Sri Lanka':'LKR','Sudan':'SDG',
  'Suriname':'SRD','Sweden':'SEK','Switzerland':'CHF','Syria':'SYP','Taiwan':'TWD','Tajikistan':'TJS','Tanzania':'TZS',
  'Thailand':'THB','Togo':'XOF','Trinidad and Tobago':'TTD','Tunisia':'TND','Turkey':'TRY','Turkmenistan':'TMT',
  'Uganda':'UGX','Ukraine':'UAH','United Arab Emirates':'AED','United Kingdom':'GBP','United States':'USD',
  'Uruguay':'UYU','Uzbekistan':'UZS','Venezuela':'VES','Vietnam':'VND','Yemen':'YER','Zambia':'ZMW','Zimbabwe':'ZWL',
};
const CURRENCY_NAMES = {
  GBP:'Pound sterling',USD:'US dollar',EUR:'Euro',CAD:'Canadian dollar',AUD:'Australian dollar',NZD:'New Zealand dollar',
  JPY:'Japanese yen',CHF:'Swiss franc',SEK:'Swedish krona',NOK:'Norwegian krone',DKK:'Danish krone',PLN:'Polish zloty',
  CZK:'Czech koruna',HUF:'Hungarian forint',RON:'Romanian leu',BGN:'Bulgarian lev',TRY:'Turkish lira',AED:'UAE dirham',
  SAR:'Saudi riyal',QAR:'Qatari riyal',KWD:'Kuwaiti dinar',BHD:'Bahraini dinar',OMR:'Omani rial',JOD:'Jordanian dinar',
  ILS:'Israeli shekel',EGP:'Egyptian pound',ZAR:'South African rand',KES:'Kenyan shilling',NGN:'Nigerian naira',
  INR:'Indian rupee',PKR:'Pakistani rupee',CNY:'Chinese yuan',HKD:'Hong Kong dollar',SGD:'Singapore dollar',
  KRW:'South Korean won',THB:'Thai baht',MYR:'Malaysian ringgit',IDR:'Indonesian rupiah',PHP:'Philippine peso',
  VND:'Vietnamese dong',MXN:'Mexican peso',BRL:'Brazilian real',ARS:'Argentine peso',CLP:'Chilean peso',
  COP:'Colombian peso',PEN:'Peruvian sol',UAH:'Ukrainian hryvnia',RUB:'Russian rouble',ISK:'Icelandic krona',
  RSD:'Serbian dinar',GEL:'Georgian lari',KZT:'Kazakhstani tenge',MAD:'Moroccan dirham',TND:'Tunisian dinar',
  XOF:'West African CFA franc',XAF:'Central African CFA franc',FKP:'Falkland pound',GIP:'Gibraltar pound',
  SHP:'Saint Helena pound',
};

// Typed or older entries ("USA", "uk") map to the list's names.
const COUNTRY_ALIASES = {
  'usa': 'United States', 'us': 'United States', 'u.s.': 'United States', 'u.s.a.': 'United States', 'america': 'United States',
  'united states of america': 'United States', 'uk': 'United Kingdom', 'u.k.': 'United Kingdom', 'gb': 'United Kingdom',
  'great britain': 'United Kingdom', 'britain': 'United Kingdom', 'england': 'United Kingdom', 'scotland': 'United Kingdom',
  'wales': 'United Kingdom', 'northern ireland': 'United Kingdom', 'uae': 'United Arab Emirates', 'czechia': 'Czech Republic',
  'korea': 'South Korea', 'holland': 'Netherlands', 'the netherlands': 'Netherlands', 'ivory coast': 'Ivory Coast',
};
function canonCountry(v) {
  const k = (v || '').trim().toLowerCase();
  if (!k) return '';
  return Object.keys(COUNTRIES).find(c => c.toLowerCase() === k) || COUNTRY_ALIASES[k] || '';
}
