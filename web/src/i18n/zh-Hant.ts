/**
 * Source of truth for UI strings. `{n}` is a placeholder and `{n|one|many}` picks a plural form.
 * The other languages are typed against these keys, so a missing one fails the type check.
 */
export const zhHant = {
  tagline: '去日本，不用再做美食功課。',
  mapLabel: '東京餐廳地圖。清單提供相同的內容，可用鍵盤操作。',
  skipToList: '跳到餐廳清單',
  close: '關閉', back: '返回清單', cancel: '取消', clear: '清除', clearAll: '全部清除', retry: '重試', undo: '復原', delete: '刪除',
  unknown: '未知',
  menu: '選單', settings: '設定', about: '關於 UmaMap',

  tabDiscover: '推薦餐廳', tabPlaces: '店家', tabSaved: '收藏',
  sheetExpand: '展開清單', sheetCollapse: '收合清單', sheetHandle: '調整清單高度，可用上下方向鍵', showMap: '看地圖',
  countPlaces: '{n} 間餐廳', placesPanel: '餐廳清單',

  searchPlaceholder: '搜尋餐廳、料理、車站', searchLabel: '搜尋餐廳、料理、地區或車站', searchResults: '搜尋結果',
  searchRestaurants: '餐廳', searchDishes: '料理', searchPlaces: '地區與車站', searchDishCount: '{n} 間有推薦',
  searchNone: '找不到「{q}」', searchCoverage: 'UmaMap 目前只收錄東京，其他城市還沒有資料。', searchClear: '清除搜尋',
  stationSuffix: '{name}站', searchHere: '搜尋這個區域', filterHere: '地圖範圍內',

  filters: '篩選', filtersActive: '篩選，已套用 {n} 項', showResults: '顯示 {n} 間餐廳', categories: '料理種類',
  openNow: '營業中', openNowHint: '以東京時間判斷，臨時休業無法得知。',
  unknownHours: '另有 {n} 間符合條件但營業時間未知，未列出。', unknownPrice: '另有 {n} 間符合條件但價格未知，未列出。',
  hoursLoading: '正在計算營業時間', hoursFailed: '無法載入營業時間計算，請重試。',
  audience: '推薦人的主要觀眾', audienceTaiwan: '台灣', audienceHongkong: '香港', audienceJapan: '日本', audienceInternational: '國際',
  budget: '每人預算上限', budgetAny: '不限', budgetUpTo: '¥{n} 以內', budgetHint: '只包含價格已知的 {n} 間。', budgetNone: '目前沒有價格已知的餐廳。',
  sort: '排序', sortRecommended: '推薦程度', sortDistance: '距離', sortNeedsPlace: '距離排序需要你的位置，或先搜尋一個車站或地區。',
  radius: '範圍（直線距離）', radiusAny: '不限', radiusFrom: '以「{name}」為中心的直線距離', radiusNeedsPlace: '先使用目前位置，或搜尋一個車站或地區。',
  myLocation: '我的位置',
  modes: '探索方式', modeTrending: '近期熱門', modeHidden: '隱藏好店', modeWalkIn: '免預約', modeSolo: '一人用餐', modeMinimalJapanese: '少說日文也行',
  modesNotEnough: '已驗證的資料還不夠，暫時無法使用。',

  locate: '顯示我的位置', locating: '正在定位', locateDenied: '沒有定位權限。可在瀏覽器設定中開啟，或改為搜尋車站。',
  locateUnavailable: '目前無法取得位置。可以改為搜尋車站或地區。', locateOutside: '你目前不在東京。地圖維持在東京，可搜尋車站來計算距離。',
  heatmap: '推薦熱度圖', mapControls: '地圖控制', zoomIn: '放大', zoomOut: '縮小',
  mapNoWebgl: '這個瀏覽器無法顯示地圖', mapNoWebglHint: '清單、搜尋和收藏仍可正常使用。',
  mapTilesFailed: '底圖載入失敗，餐廳位置仍可使用。', mapLoading: '正在載入地圖',

  loading: '正在載入餐廳', loadFailed: '無法載入餐廳資料', loadFailedHint: '請檢查網路連線後再試一次。',
  offline: '目前離線，顯示上次下載的資料。', emptyData: '還沒有已驗證的餐廳', emptyDataHint: '資料通過查證後會出現在這裡。',
  emptyResults: '沒有符合條件的餐廳', emptyResultsHint: '放寬條件，或移動地圖看看其他區域。',
  skipped: '有 {n} 筆資料格式錯誤，已略過。',

  straight: '直線距離 {d}', straightShort: '直線 {d}', recommendedBy: '{n} 位創作者推薦',
  open: '營業中', closed: '休息中', opensAt: '{t} 開始營業', closesAt: '營業至 {t}', open24: '24 小時營業',

  savePlace: '收藏「{name}」', unsavePlace: '取消收藏「{name}」', removedToast: '已取消收藏「{name}」',
  share: '分享', shareCopied: '已複製連結', shareFailed: '無法複製連結',
  directionsGoogle: 'Google 地圖', directionsApple: 'Apple 地圖', directions: '步行路線', directionsHint: '實際步行路線與時間請以地圖 App 為準。',
  nearestStation: '最近車站', area: '地區',
  why: '為什麼推薦', whyNote: '這代表有多少創作者推薦，不代表食物好壞。',
  reasonCreators: '{n} 位不同的創作者推薦', reasonPlatforms: '出現在 {n} 個平台', reasonRecent: '最近一次推薦在 {n} 天前', reasonRecentPlain: '近期有人推薦',
  reasonVerified: '地點已查證', reasonSingle: '目前只有一個來源',
  sources: '推薦來源', watchOn: '在 {p} 觀看', openOn: '在 {p} 開啟',
  openAt: '在 {p} 從 {t} 開始看', openPost: '開啟原文', publishedOn: '{d} 發布', publishedUnknown: '發布日期未知', untitled: '（標題未知）',
  dishes: '推薦料理', info: '店家資訊', price: '價格', priceFrom: '¥{a} 起', priceRange: '¥{a}–{b}', approx: '約 {v}', pricePost: '價格來源',
  hours: '營業時間', hoursUnparsed: '營業時間（原始資料）', hoursSourceOsm: '來源：OpenStreetMap', hoursSourcePost: '來源：推薦貼文', hoursSourceOfficial: '來源：官方網站', checkedOn: '{d} 確認', today: '今天', dayClosed: '公休',
  lastOrder: '最後點餐', walkIn: '免預約入店', walkInYes: '可以', walkInNo: '不行', reservation: '訂位',
  resRequired: '必須訂位', resRecommended: '建議訂位', resAccepted: '可訂位', resNot: '不接受訂位',
  payment: '付款方式', payCashOnly: '只收現金', payCash: '現金', payCard: '信用卡', payIc: '交通 IC 卡', payQr: '行動支付',
  solo: '一人用餐', soloYes: '適合', soloNo: '較不適合', ticketMachine: '食券機', ticketYes: '有', ticketNo: '沒有',
  address: '地址', copyAddress: '複製地址', addressCopied: '已複製地址', website: '官方網站', reserve: '前往訂位', alsoServes: '也供應',
  unknownGroup: '尚無資料', unknownGroupHint: '以下項目未知，前往前請先確認。',
  verification: '查證', verifiedTwo: '貼文地址與 OpenStreetMap 上的店家位置相符', verifiedHuman: '由人工確認地點', viewOsm: '在 OpenStreetMap 查看',

  savedEmpty: '還沒有收藏', savedEmptyHint: '點餐廳旁的書籤圖示，就會存在這個裝置上。', savedOnDevice: '收藏只存在這個裝置。',
  savedAll: '全部', lists: '清單', newList: '新增清單', listName: '清單名稱', createList: '建立', listExists: '已有同名清單。',
  deleteList: '刪除清單「{name}」', deleteListConfirm: '刪除清單「{name}」？餐廳仍會留在收藏中。', addToLists: '加入清單',
  visited: '去過了', markVisited: '標記為去過', filterVisited: '去過', filterUnvisited: '還沒去', notes: '筆記', notesPlaceholder: '想點什麼、什麼時候去', notesSaved: '自動儲存在這個裝置',
  showSavedOnMap: '只在地圖顯示收藏', missingPlace: '已不在目前的資料中',
  exportSaved: '匯出收藏', importSaved: '匯入收藏', importDone: '已匯入 {n} 間餐廳',
  importErrorJson: '這個檔案不是有效的 JSON。', importErrorFormat: '這不是 UmaMap 的收藏檔案。', importErrorVersion: '這個檔案來自不支援的版本。',
  importErrorEntry: '第 {n} 筆餐廳資料格式錯誤，沒有匯入任何內容。', importErrorSize: '檔案太大（上限 2 MB）。',
  storageFailed: '目前無法儲存收藏，關閉頁面後會消失。系統會自動再試，也可以先匯出備份。',

  language: '語言', theme: '外觀', themeSystem: '跟隨系統', themeLight: '淺色', themeDark: '深色',
  currency: '匯率換算', currencyHint: '輸入你查到的匯率後，價格旁會顯示約略金額。未輸入時只顯示日圓。', currencyRate: '100 日圓等於多少 {c}', currencyInvalid: '請輸入大於 0 的數字。',

  aboutHow: '資料怎麼來', aboutHowText: '我們從創作者公開的推薦中整理店名、地址與料理，只保留事實與原文連結，不轉載文章、照片或影片。',
  aboutVerify: '怎麼查證', aboutVerifyText: '店家要有真實的推薦來源，而且地址必須與 OpenStreetMap 上的同名店家位置相符，或經人工確認，才會列為推薦餐廳。查不到的資訊會標示為未知。「{name}周邊其他店家」是另外取自 OpenStreetMap 的名單，可能不完整，我們沒有查證。',
  aboutRank: '排序方式', aboutRankText: '推薦程度依不同創作者的人數、最近推薦時間與資料新舊計算。不使用 Google、Tabelog 評分，也不使用觀看數或按讚數。',
  aboutPrivacy: '隱私', aboutPrivacyText: '不需要註冊。你的位置只在這個裝置上使用，收藏也只存在這個裝置。載入地圖時，OpenFreeMap 會收到你所看區域的圖磚請求。你使用時，這個 App 不會連線到影片平台，點開來源或搜尋連結時才會前往該平台。',
  aboutNumbers: '目前收錄', aboutCreators: '{n} 位創作者', aboutPosts: '{n} 則來源', aboutUpdated: '資料更新於 {d}', aboutAttribution: '資料與軟體授權',
  linkMissing: '找不到連結中的餐廳，可能已從資料中移除。', linkUnchecked: '目前無法確認連結中的餐廳。',
  linkChecking: '正在確認連結', unsavedTitle: '收藏還沒儲存', unsavedText: '目前無法儲存到這個裝置，重新載入後這些收藏會消失。請先匯出備份，之後可以再匯入。', reloadAnyway: '仍要重新載入',
  mapFailed: '地圖載入失敗', reloadPage: '重新載入頁面', creatorUnnamed: '{p} 創作者', untitledVideo: '{p} 影片', untitledPost: '{p} 貼文',
  isVideo: '（影片）', hasVideo: '有影片',
  unknownAudience: '另有 {n} 間符合條件，但推薦人的觀眾未知，未列出。', importShortened: '有 {n} 則筆記合併後超過 2,000 字，已截短。',

  areaSwitch: '顯示{name}周邊其他店家', areaSwitchHint: '資料來自 OpenStreetMap，可能不完整，也不是推薦名單',
  areaLoading: '正在載入{name}周邊的店家', areaFailed: '無法載入{name}周邊的店家，推薦餐廳不受影響。',
  areaJump: '看其他 {n} 間', areaRecommended: '創作者推薦', areaOthers: '{name}周邊其他店家', countBoth: '推薦 {n} 間，其他 {m} 間',
  areaOthersNote: '來自 OpenStreetMap（{d}），我們沒有查證。除了標示影片的店家，目前的資料中沒有創作者推薦這些店。', areaOrder: '依與{name}的直線距離排列。',
  areaMore: '再顯示 {n} 間（還有 {rest} 間）', areaNoResults: '沒有符合條件的其他店家。',
  unknownCategory: '另有 {n} 間料理種類未知，未列出。', areaUnjudged: '預算、觀眾和探索方式需要創作者的資料，有 {n} 間沒有這些資料，未列出。',
  placeUnverified: '這家店來自 OpenStreetMap，我們沒有查證。目前的資料中沒有創作者推薦這家店。',
  placeOnlyVideos: '這家店來自 OpenStreetMap，我們沒有查證。除了下方列出的影片，目前的資料中沒有其他創作者推薦。',
  placeDistance: '離{name}直線 {d}', osmDate: '地圖資料日期 {d}', placeVideos: '介紹這家店的影片', placeVideosNote: '影片只代表有人介紹過，不代表我們查證過店家資訊。', placeVideoCount: '{n} 部影片',
  extraVideos: '額外影片（不計入推薦）',
  findVideos: '搜尋影片', findOn: '搜尋 {p}', findVideosNote: '會以「{q}」搜尋。這是各平台的搜尋結果，不是查證過的推薦，也可能出現其他店家。TikTok、Instagram 和 Facebook 會要求登入。',
  kind_restaurant: '餐廳', kind_cafe: '咖啡廳', kind_fast_food: '速食', kind_pub: '居酒屋或酒館', kind_bar: '酒吧', kind_ice_cream: '冰品', kind_food_court: '美食街',

  cat_ramen: '拉麵', cat_sushi: '壽司', cat_yakiniku: '燒肉', cat_wagyu: '和牛', cat_tonkatsu: '炸豬排', cat_gyukatsu: '炸牛排', cat_hamburg_steak: '漢堡排', cat_curry: '咖哩',
  cat_udon: '烏龍麵', cat_soba: '蕎麥麵', cat_tempura: '天婦羅', cat_unagi: '鰻魚飯', cat_yakitori: '串燒', cat_izakaya: '居酒屋', cat_kaisendon: '海鮮丼',
  cat_gyoza: '煎餃', cat_matcha: '抹茶', cat_dessert: '甜點', cat_cafe: '咖啡廳', cat_bakery: '麵包店', cat_street_food: '小吃', cat_other: '其他',

  plat_youtube: 'YouTube', plat_instagram: 'Instagram', plat_tiktok: 'TikTok', plat_xiaohongshu: '小紅書', plat_facebook: 'Facebook', plat_threads: 'Threads',
  plat_blog: '部落格', plat_official: '官方', plat_user: '使用者提供',
} as const

export type Key = keyof typeof zhHant
export type Messages = Record<Key, string>
