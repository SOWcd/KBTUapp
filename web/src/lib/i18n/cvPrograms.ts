import { i18n } from './index.svelte';

type Program = readonly [id: string, kk: string, ru: string, en: string];

// The supplied KBTU undergraduate catalogue. Group IDs use the app's school slugs.
export const cvProgramGroups: readonly { id: string; school: string; programs: readonly Program[] }[] = [
  { id: 'site', school: 'SITE', programs: [
    ['site-automation', 'Автоматтандыру және басқару', 'Автоматизация и управление', 'Automation and Control'],
    ['site-information-systems', 'Ақпараттық жүйелер', 'Информационные системы', 'Information Systems'],
    ['site-computer-technology', 'Есептеу техникасы және бағдарламалық қамтамасыз ету', 'Вычислительная техника и программное обеспечение', 'Computer Technology and Software'],
    ['site-it-management', 'Ақпараттық технологияларды басқару', 'Менеджмент в ИТ', 'IT Management'],
    ['site-robotics', 'Робототехника және мехатроника', 'Робототехника и мехатроника', 'Robotics and Mechatronics'],
    ['site-data-science', 'Деректер туралы ғылым және жасанды интеллект', 'Наука о данных и искусственный интеллект', 'Data Science and Artificial Intelligence'],
    ['site-games', 'Ойындарды әзірлеу', 'Разработка игр', 'Game Development'],
  ] },
  { id: 'seogi', school: 'SEOGI', programs: [
    ['seogi-petroleum', 'Мұнай-газ ісі', 'Нефтегазовое дело', 'Petroleum Engineering'],
    ['seogi-uranium', 'Уран ісі', 'Урановое дело', 'Uranium Engineering'],
    ['seogi-upc', 'Мұнай инженериясы (UPC)', 'Нефтяная инженерия (UPC)', 'Petroleum Engineering (UPC)'],
  ] },
  { id: 'geology', school: 'SG', programs: [
    ['sg-exploration', 'Геология және пайдалы қазбалар кен орындарын барлау', 'Геология и разведка месторождений полезных ископаемых', 'Geology and Exploration of Mineral Deposits'],
    ['sg-geoinformatics', 'Геоинформатика және геофизика', 'Геоинформатика и геофизика', 'Geoinformatics and Geophysics'],
  ] },
  { id: 'business', school: 'BS', programs: [
    ['bs-management', 'Менеджмент', 'Менеджмент', 'Management'],
    ['bs-finance', 'Қаржы', 'Финансы', 'Finance'],
    ['bs-accounting', 'Есеп және аудит', 'Учёт и аудит', 'Accounting and Auditing'],
    ['bs-marketing', 'Маркетинг', 'Маркетинг', 'Marketing'],
    ['bs-entrepreneurship', 'Кәсіпкерлік', 'Предпринимательство', 'Entrepreneurship'],
    ['bs-business-management', 'Бизнес және менеджмент', 'Бизнес и менеджмент', 'Business and Management'],
    ['bs-ai', 'Бизнес-талдау және жасанды интеллект', 'Бизнес-аналитика и искусственный интеллект', 'Business Analytics and Artificial Intelligence'],
    ['bs-administration', 'Іскерлік әкімшілік', 'Бизнес-администрирование', 'Business Administration'],
  ] },
  { id: 'ise', school: 'ISE', programs: [
    ['ise-economics', 'Экономика', 'Экономика', 'Economics'],
    ['ise-finance', 'Қаржы және экономика', 'Финансы и экономика', 'Finance and Economics'],
    ['ise-information-systems', 'Бизнестегі ақпараттық жүйелер', 'Информационные системы в бизнесе', 'Information Systems in Business'],
    ['ise-modeling', 'Экономикалық-математикалық және компьютерлік модельдеу', 'Экономико-математическое и компьютерное моделирование', 'Economic-Mathematical and Computer Modeling'],
    ['ise-computational-economics', 'Компьютерлік ғылымдар және есептеу экономикасы', 'Компьютерные науки и вычислительная экономика', 'Computer Science and Computational Economics'],
  ] },
  { id: 'ise-uol', school: 'ISE · University of London', programs: [
    ['ise-uol-data', 'Деректер туралы ғылым және бизнес-аналитика', 'Наука о данных и бизнес-аналитика', 'Data Science and Business Analytics'],
    ['ise-uol-mathematics', 'Математика және экономика', 'Математика и экономика', 'Mathematics and Economics'],
  ] },
  { id: 'sam', school: 'SAM', programs: [
    ['sam-modeling', 'Математикалық және компьютерлік модельдеу', 'Математическое и компьютерное моделирование', 'Mathematical and Computer Modeling'],
  ] },
  { id: 'kma', school: 'KMA', programs: [
    ['kma-navigation', 'Кеме жүргізу', 'Судовождение', 'Navigation'],
    ['kma-marine-engineering', 'Кеменің энергетикалық қондырғыларын пайдалану', 'Эксплуатация судовых энергетических установок', 'Marine Engineering'],
    ['kma-electrical', 'Кеменің электр жабдықтары мен автоматика құралдарын пайдалану', 'Эксплуатация судового электрооборудования и средств автоматики', 'Operation of Ship Electrical Equipment and Automation Systems'],
  ] },
  { id: 'sce', school: 'SCE', programs: [
    ['sce-organic-chemistry', 'Органикалық заттардың химиялық технологиясы', 'Химическая технология органических веществ', 'Chemical Technology of Organic Substances'],
  ] },
  { id: 'smsgt', school: 'SMSGT', programs: [
    ['smsgt-materials', 'Инженерлік физика және жаңа материалдар технологиялары', 'Инженерная физика и технологии новых материалов', 'Engineering Physics and Technologies of New Materials'],
  ] },
  { id: 'law', school: 'LAW', programs: [
    ['law-digital', 'Ақпараттық технологиялар және цифрлық құқық', 'Информационные технологии и цифровое право', 'Information Technology and Digital Law'],
  ] },
];

const programs = new Map(cvProgramGroups.flatMap((group) => group.programs.map((program) => [program[0], program] as const)));
const label = { kk: 1, ru: 2, en: 3 } as const;

export const cvProgramName = (id: string): string | undefined => programs.get(id)?.[label[i18n.lang]];
export const cvProgramLabel = (id: string): string => cvProgramName(id) ?? id;
