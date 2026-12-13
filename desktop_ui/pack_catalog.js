export const catalogKinds={
 mod:{label:'Моды',icon:'cube',noun:'мода',placeholder:'Поиск модов',hint:'По версии игры и загрузчику выбранной сборки.',
  categories:{adventure:'Приключения',cursed:'Хоррор и странности',decoration:'Декор',economy:'Экономика',equipment:'Снаряжение',food:'Еда',
 'game-mechanics':'Механики',library:'Библиотека',magic:'Магия',management:'Управление',minigame:'Мини-игры',mobs:'Мобы',optimization:'Оптимизация',
 social:'Общение',storage:'Хранение',technology:'Технологии',transportation:'Транспорт',utility:'Утилиты',worldgen:'Генерация мира'}},
 modpack:{label:'Модпаки',icon:'box',noun:'модпака',placeholder:'Поиск модпаков',hint:'Каждый модпак устанавливается как отдельная сборка.',
  categories:{adventure:'Приключения',challenging:'Повышенная сложность',combat:'Бои','kitchen-sink':'Всё в одном',lightweight:'Лёгкие',
   magic:'Магия',multiplayer:'Сетевая игра',optimization:'Оптимизация',quests:'Задания',technology:'Технологии'}},
 shader:{label:'Шейдеры',icon:'sun',noun:'шейдера',placeholder:'Поиск шейдеров',hint:'По версии игры. Для запуска понадобится поддержка шейдеров.',
  categories:{atmosphere:'Атмосфера',bloom:'Свечение',cartoon:'Мультяшные','colored-lighting':'Цветное освещение',cursed:'Странности',
   fantasy:'Фэнтези',foliage:'Листва',high:'Высокая нагрузка',low:'Низкая нагрузка',medium:'Средняя нагрузка','path-tracing':'Трассировка путей',
   pbr:'PBR',potato:'Для слабых ПК',realistic:'Реалистичные',reflections:'Отражения',screenshot:'Для скриншотов',
   'semi-realistic':'Полуреалистичные',shadows:'Тени','vanilla-like':'В стиле Minecraft'}},
 resourcepack:{label:'Ресурспаки',icon:'grid',noun:'ресурспака',placeholder:'Поиск ресурспаков',hint:'По версии игры. Установленный набор можно включить в настройках Minecraft.',
  categories:{'8x-':'8× и меньше','16x':'16×','32x':'32×','48x':'48×','64x':'64×','128x':'128×','256x':'256×','512x+':'512× и выше',
   audio:'Звук',blocks:'Блоки',combat:'Бои','core-shaders':'Встроенные шейдеры',cursed:'Странности',decoration:'Декор',entities:'Существа',
   environment:'Окружение',equipment:'Снаряжение',fonts:'Шрифты',gui:'Интерфейс',items:'Предметы',locale:'Переводы',modded:'Для модов',
   models:'Модели',realistic:'Реалистичные',simplistic:'Минимализм',themed:'Тематические',tweaks:'Улучшения',utility:'Утилиты','vanilla-like':'В стиле Minecraft'}}
};

export function catalogFilters(kind){
 return {kind,query:'',category:'',visibility:'all',sort:'auto'};
}
