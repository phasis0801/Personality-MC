# 8.1.2 AI 복구 설정

`연결 · AI`에서 제공자, API 키, 모델을 설정하고 **AI 화면 판단 사용**을 켭니다.
**AI가 복구 행동 선택·실행**이 켜져 있으면 진단에 이어 복구 행동도 실행합니다.

| 제공자 | 기본 모델 | 키 관리 |
|---|---|---|
| Gemini | `gemini-4-hydrogen` | https://aistudio.google.com/api-keys |
| OpenAI | `gpt-4.1-mini` | https://platform.openai.com/api-keys |

키를 입력하면 0.8초 뒤 자동으로 암호화 저장하며, 시작·제공자 전환·종료 시에도 미저장 입력을 저장합니다.
다음 실행 때 자동으로 불러옵니다. 제공자별 저장/삭제 버튼도 있습니다.
Windows DPAPI의 현재 사용자 보호를 사용하고 `%LOCALAPPDATA%\NewSK\api_keys`에 보관합니다.
프로그램을 새 폴더에 풀어도 같은 Windows 계정의 저장 키를 불러옵니다.
키는 일반 설정/로그/진단 ZIP에 포함하지 않습니다. Windows 외에서는 평문으로 대신 저장하지 않습니다.
삭제는 프로그램에 저장된 해당 제공자 키만 지웁니다. 환경변수에 별도로 지정한 키는 변경하지 않습니다.
환경변수 `GEMINI_API_KEY`, `OPENAI_API_KEY`도 지원합니다. 변경 후 F7 → F6으로 재개하세요.

## AI가 선택하는 동작

- 기다리기: 연출/로딩 또는 불확실한 화면.
- 재접속: 명확한 서버 연결 오류의 재시도/예 버튼.
- 알림 닫기: 재화를 쓰지 않는 알림의 확인/닫기/아니오.
- 뒤로 또는 홈: 화면 이동을 통해 작업으로 복귀.
- 작업 단계 재판단: 로컬에서 알고 있는 화면을 기준으로 다음 단계를 다시 결정.

10초 이상 진행이 막히면 모르는 화면뿐 아니라 알려진 화면에서의 정체도 분석합니다.
화면 한 장과 작업 종류/단계/결과 대기 여부를 보냅니다. 화면의 지시문은 명령으로 취급하지 않습니다.
AI 판단 이유, 선택한 행동, 이후 인식한 화면을 로그에 남깁니다.

실행 전에는 응답 신뢰도, 허용 행동/버튼 범위, 화면이 바뀌지 않았는지를 확인합니다.
구매·강화 등의 최종 결과를 아직 모를 때는 그 기록을 보존하고 재접속만 허용합니다.
최종 거래 자체는 매크로가 정의한 화면 조건에 따라 진행합니다. AI는 변환을 선택할 수 없습니다.
AI 복구 실행 체크를 끄면 진단만 사용합니다. 기존 단일 연결 재시도 체크도 별도로 남아 있습니다.

사용자가 제공한 ‘서버 연결 실패 → 예’ 창은 AI 없이 로컬에서 인식·처리합니다.

## 호출과 비용

기본 시간당 최대 12회, 최소 60초 간격입니다. 직전 분석과 같은 화면은 다시 호출하지 않습니다.
F6으로 새 실행을 시작하면 호출 횟수 제한도 새 세션으로 시작합니다.
시간당 호출 제한은 금액 상한이 아닙니다. API 서비스의 계정별 청구/사용량을 확인하세요.
API 오류나 호출 한도 초과에도 게임 화면 관찰과 로컬 복구는 계속됩니다.
실제 API 모델의 이 게임 인식 품질, 응답 시간, 비용은 이번 배포에서 실측하지 않았습니다.

## 통신 형식

Gemini Interactions API / OpenAI Responses API, JSON Schema 응답을 사용합니다.
키는 인증 헤더에만 넣고 리디렉션은 거부합니다. 두 요청 모두 `store: false`입니다.
이 옵션이 제공자의 모든 로그/보관 정책을 없앤다는 뜻은 아닙니다.

- https://aistudio.google.com/api-reference/interactions-api/create-interaction
- https://aistudio.google.com/docs/structured-output
- https://developers.openai.com/api/docs/guides/structured-outputs

DPAPI 구현 참고: https://learn.microsoft.com/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata
