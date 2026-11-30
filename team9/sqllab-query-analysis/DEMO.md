# SQL Lab 쿼리 사전 분석 — 시연 순서

시연에서 그대로 따라 할 수 있게 쿼리와 기대 결과를 순서대로 적었다. 쿼리는 모두 examples DB에 실제로 있는 테이블(`birth_names`, `bart_lines`, `project_management`, `hierarchical_dataset`)을 쓴다. 결과는 2026-11-29에 떠 있는 서버에서 확인한 값이다.

전체는 5~7분 분량이다. 시간이 모자라면 1 → 3 → 4만 해도 기능의 핵심이 보인다.

## 0. 시연 전 준비

| 확인할 것 | 방법 | 정상일 때 |
| --- | --- | --- |
| 컨테이너 | `docker compose -f docker-compose-light.yml ps` | `db-light`, `superset-light`(healthy), `superset-node-light`가 Up |
| 접속 | `http://localhost:9001` → `admin` / `admin` → 상단 SQL → SQL Lab | 편집기가 보인다 |
| DB 선택 | 왼쪽 위에서 `examples` | `postgresql examples`로 표시된다 |
| 기능 플래그 | 편집기 툴바 | 벌레 아이콘(분석)과 톱니 아이콘(설정)이 보인다 |
| 설정 초기화 | 톱니 → Restore defaults → Save | 이전 연습 때 바꾼 설정이 남지 않는다 |
| "다시 묻지 않기" 초기화 | 브라우저 새로고침 | 3번에서 모달이 다시 뜬다 |

- 컨테이너가 내려가 있으면 `REPORT.md` 3절의 순서로 올린다. 프론트를 먼저 올리고, 타입 검사가 끝난 뒤 백엔드를 올린다. 5분쯤 걸리므로 시연 직전에 하지 않는다.
- 시연하는 동안 `superset-frontend/` 아래 파일은 고치지 않는다. 메모리가 모자라 프론트 컨테이너가 죽는다.

## 1. 정상 쿼리 — 아무 표시 없이 실행된다

```sql
SELECT name, num FROM birth_names WHERE state = 'CA' LIMIT 10
```

Run을 누른다. 배너도 모달도 없이 바로 실행되고 10행이 나온다.

말할 것: 분석은 Run을 누를 때마다 자동으로 돌지만, 문제가 없으면 사용자는 아무 차이도 느끼지 못한다. 분석 응답은 보통 10ms 안팎이다.

## 2. `SELECT *` — 정보 배너가 뜨고 실행은 된다

```sql
SELECT * FROM birth_names WHERE gender = 'boy' LIMIT 10
```

Run을 누른다. 편집기 바로 아래에 파란 배너("SELECT * returns every column. List only the columns you need.")가 뜨고, 쿼리는 그대로 실행되어 10행이 나온다.

말할 것: 정보 수준은 알려 주기만 하고 실행을 막지 않는다. 배너 오른쪽의 "Hide details"로 접을 수 있다.

## 3. 쉼표 조인 — 실행 전에 확인을 받는다

```sql
SELECT * FROM bart_lines, project_management
```

| 순서 | 누르는 것 | 기대 결과 |
| --- | --- | --- |
| 3-1 | Run | 빨간 배너(항목 3개)와 "Run this query anyway?" 모달이 뜬다. 쿼리는 아직 실행되지 않았다 |
| 3-2 | 모달의 Cancel | 모달이 닫히고 결과 창은 그대로다. 실행되지 않았다 |
| 3-3 | 다시 Run → Run anyway | 실행되어 90행이 나온다(5행 × 18행) |

말할 것: 두 테이블을 잇는 조건이 없어서 행이 곱해진다. 여기서는 90행이지만 큰 테이블이면 수억 행이 된다. 위험 수준은 사용자가 한 번 더 확인해야 실행된다.

이어서, 조건을 넣으면 경고가 사라지는 것을 보여 준다. 같은 테이블을 두 번 읽어 부모-자식을 붙이는 쿼리다.

```sql
SELECT c.name AS child, p.name AS parent
FROM hierarchical_dataset c, hierarchical_dataset p
WHERE c.parent = p.id
```

Run을 누르면 배너 없이 바로 실행되고 11행이 나온다. 마지막 줄(`WHERE c.parent = p.id`)을 지우고 Run을 누르면 다시 빨간 배너와 모달이 뜬다(실행하면 12 × 12 = 144행).

말할 것: 쉼표 조인이라는 문법이 아니라 "테이블들이 조건으로 이어져 있는가"를 본다.

## 4. 설정 변경 — 규칙을 끄면 바로 실행된다

| 순서 | 누르는 것 | 기대 결과 |
| --- | --- | --- |
| 4-1 | 톱니 아이콘 | 설정 모달이 열린다. 규칙 다섯 개의 스위치와 수준이 보인다 |
| 4-2 | "Join without a join condition" 스위치를 끄고 Save | 모달이 닫힌다 |
| 4-3 | 3번의 쉼표 조인 쿼리를 넣고 Run | 모달 없이 바로 실행된다. 배너는 파란색(항목 2개)으로 바뀐다 |
| 4-4 | 브라우저 새로고침 → 톱니 | 스위치가 꺼진 채로 남아 있다(브라우저에 저장된다) |
| 4-5 | Restore defaults → Save | 원래대로 돌아온다. 3번 쿼리에서 다시 모달이 뜬다 |

말할 것: 설정은 사용자·브라우저별로 저장된다. 규칙마다 켜고 끄거나 수준을 바꿀 수 있고, "Ask for confirmation before running"에서 확인을 받는 기준(위험 / 주의 이상 / 묻지 않음)도 바꿀 수 있다.

## 5. 플래그 끔 — 기존 SQL Lab과 똑같다

기능 플래그 `SQLLAB_QUERY_ANALYSIS`를 끄면 SQL Lab은 6.1.0과 똑같이 동작한다.

1. `docker/.env-local`에서 `SUPERSET_FEATURE_SQLLAB_QUERY_ANALYSIS=true` 줄을 지운다(앞에 `#`을 붙여도 된다).
2. 백엔드만 다시 만든다.

   ```bash
   docker compose -f docker-compose-light.yml up -d --no-deps superset-light
   ```

3. 30~40초 뒤(11-29에 잰 값은 35초) `docker compose -f docker-compose-light.yml ps`에서 `superset-light`가 healthy가 되면 브라우저를 새로고침한다.

| 확인할 것 | 기대 결과 |
| --- | --- |
| 툴바 | 벌레 아이콘과 톱니 아이콘이 없다 |
| 3번의 쉼표 조인 쿼리를 넣고 Run | 배너도 모달도 없이 바로 실행된다(90행) |

다시 켤 때는 지운 줄을 되살리고 같은 명령을 실행한다.

- `up -d`만 치면 안 된다. 컨테이너 넷이 모두 다시 만들어지면서 메모리가 넘친다. 반드시 `--no-deps superset-light`를 붙인다.
- 백엔드가 다시 뜨는 30~40초 동안은 화면이 응답하지 않고, 끄고 켜는 데 합쳐서 두 번 기다려야 한다. 라이브로 하기 부담스러우면 이 단계는 캡처(`screenshots/14-server-flag-off.png`)로 보여 주고, 시연이 끝난 뒤에 직접 해 보인다.

## 시간이 남으면

| 보여 줄 것 | 쿼리 | 기대 결과 |
| --- | --- | --- |
| 실행하지 않고 분석만 | `DELETE FROM bart_lines` 를 넣고 **벌레 아이콘**(Run이 아니다) | 실행하지 않고 빨간 배너만 뜬다("DELETE without a WHERE clause changes every row of the table.") |
| 한 행짜리 소스는 곱이 아니다 | `WITH m AS (SELECT max(num) AS mx FROM birth_names) SELECT name, num, m.mx FROM m CROSS JOIN birth_names WHERE state = 'CA' LIMIT 10` | CROSS JOIN이지만 배너 없이 실행된다(10행). m은 한 행이라 행 수를 늘리지 않는다 |
| `ON`이 있어도 잇지 않으면 곱이다 | `SELECT l.name, p.project FROM bart_lines l JOIN project_management p ON TRUE WHERE l.name IS NOT NULL` 를 넣고 Run → Cancel | 빨간 배너와 모달이 뜬다 |
| 여러 문장 중 하나만 실행 | 1번 쿼리 끝에 `;`를 붙이고 다음 줄에 3번 쿼리를 넣은 뒤, 둘째 줄에 커서를 두고 Ctrl+Shift+Enter | 둘째 문장만 분석되어 모달이 뜬다. Run anyway를 누르면 그 문장만 실행된다 |

R1이 어떻게 판정하는지는 `team9/features/sqllab-query-analysis.md` 2절 "R1 판정 방식"에 있다.

## 문제가 생기면

| 증상 | 원인과 대응 |
| --- | --- |
| 3번에서 모달이 안 뜬다 | 앞에서 "Don't ask again in this tab"을 체크했거나 4번에서 규칙을 끈 채다. 새로고침하고, 톱니 → Restore defaults → Save |
| 벌레·톱니 아이콘이 없다 | 플래그가 꺼져 있다. `docker/.env-local`에 플래그 줄이 있는지 보고 5번의 명령으로 백엔드를 다시 만든다 |
| 쿼리를 고쳤는데 배너가 그대로다 | 배너는 마지막 분석 결과다. Run이나 벌레 아이콘을 누르면 바뀐다 |
| 화면이 뜨지 않는다 | 프론트 컨테이너가 죽었을 수 있다. `docker compose -f docker-compose-light.yml ps -a`로 확인하고 `REPORT.md` 3절의 순서로 살린다 |
