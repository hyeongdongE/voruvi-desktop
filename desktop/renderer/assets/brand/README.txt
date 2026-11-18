VORUVI — 최종 로고 (Curve · 곡선 맞물림형)
==========================================

AI Supervisor 원본의 '마주 보는 두 패널' 구조를 유지하고, 계단 홈과 화살촉을
하나의 곡선으로 정리한 최종 심볼입니다. 워드마크는 Albert Sans Medium이며,
모든 SVG는 글자를 아웃라인 처리해 폰트 설치 없이 그대로 사용할 수 있습니다.

폴더 구성
---------
svg/       벡터 원본
png/       래스터 파일 (투명 배경)
preview/   최종 보드, 원본 대비 비교 보드 이미지 (2배 해상도)

svg/
  symbol.svg                    심볼 (밝은 배경)
  symbol-reverse.svg            심볼 (어두운 배경)
  symbol-mono-green.svg         심볼 단색 그린
  symbol-mono-ivory.svg         심볼 단색 아이보리 (어두운 배경)
  symbol-small.svg              32px 이하 전용 (곡선 간격을 넓힌 버전)
  logo-horizontal.svg           가로형 메인 로고
  logo-horizontal-reverse.svg   가로형 반전
  logo-horizontal-mono-green.svg 가로형 단색
  logo-stacked.svg              세로형 (온보딩·피치 자료)
  logo-stacked-reverse.svg      세로형 반전
  logo-tagline.svg              태그라인 버전 "From request to result."
  logo-tagline-reverse.svg      태그라인 버전 반전
  app-icon.svg                  앱 아이콘 (라운드)
  app-icon-light.svg            앱 아이콘 밝은 버전
  app-icon-square.svg           앱 아이콘 사각 (iOS/Android 마스크용)
  favicon.svg                   파비콘 (소형 전용 형태)

png/
  app-icon-1024 / 512 / 256 / 192 / 48.png
  app-icon-light-512.png
  apple-touch-icon-180.png
  favicon-16.png, favicon-32.png, favicon.ico (16/32/48)
  app-icon-windows.ico          Windows 데스크톱 앱용 (16/24/32/48/256)
  symbol-512.png, symbol-reverse-512.png
  logo-horizontal(.png / -reverse.png), logo-tagline(.png / -reverse.png)  가로 1600px
  logo-stacked(.png / -reverse.png)  세로 900px

컬러
----
Deep green   #1E3A2F   메인 / 심볼 / 버튼
Sand         #A47F4A   밝은 배경 위 샌드 (아이보리 대비 약 3.3:1)
Sand light   #C4A979   어두운 배경 위 샌드 (그린 대비 약 5.5:1)
Sand surface #E7DDCA   보조 서피스
Ivory        #F6F2EA   배경 / 반전 로고
Ivory light  #FBF9F4   카드·밝은 서피스
Ink          #16211B   워드마크 텍스트

참고: 원본 AI Supervisor의 딥그린은 #0F2D23으로 조금 더 어둡습니다.
원본 그린을 계속 쓰려면 위 #1E3A2F 자리에 바꿔 적용하면 됩니다.

사용 가이드
-----------
- 32px 이하(파비콘, 작업 표시줄, 사이드바)는 favicon.svg / symbol-small.svg를 사용하세요.
- 최소 여백: 심볼 높이의 1/4 이상을 사방에 확보하세요.
- 샌드 #A47F4A는 밝은 배경에서만, #C4A979는 어두운 배경에서만 사용하세요.

폰트: Albert Sans (Google Fonts, SIL Open Font License)
