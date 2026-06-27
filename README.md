# 설문찰칵 하네스

종이 설문 PDF/이미지를 템플릿 기반으로 읽고, 문항별 코딩값과 정확도 리포트를 만드는 테스트 하네스입니다.

## 핵심 구조

- `templates/*.json`: 설문 양식별 문항, 선택지, 마킹 영역 좌표
- `input/photos/`: 휴대폰 촬영 테스트 파일 30장을 넣을 폴더
- `input/answer_key_sample.csv`: 정답 데이터 형식 예시
- `outputs/`: 인식 결과 CSV, 정확도 리포트, 디버그 이미지
- `survey_harness/`: 공통 인식 엔진

다른 설문 양식은 새 JSON 템플릿을 추가하면 됩니다. 엔진 코드를 바꾸지 않고 템플릿만 바꾸는 것이 목표입니다.

## 1. 샘플 PDF 구조 확인

```powershell
python -m survey_harness inspect ".\샘플데이터.pdf" --output-dir outputs\inspect
```

생성된 `outputs/inspect/*.png`를 열어 문항별 마킹 칸의 위치를 확인합니다.

PDF가 DRM/암호화 문서이면 렌더링할 수 없습니다. 이 경우 원본을 그대로 쓰지 말고, 보안 문제가 없는 범위에서 **인쇄 -> PDF 저장** 또는 **PNG/JPG 이미지로 내보내기**를 한 뒤 그 파일을 입력으로 사용하세요.

## 2. 템플릿 등록

앞으로 양식은 PDF로 받는 것을 기본 흐름으로 둡니다. 빈 양식 PDF가 있으면 먼저 템플릿을 생성합니다.

템플릿을 만들기 전에 Codex가 먼저 확인할 질문:

```text
이 양식에서 복수 선택이 가능한 문항 번호가 있나요? 예: 3, 7-10. 없으면 "없음"이라고 답해주세요.
```

다중응답 문항이 없으면 `--multi`를 비워둡니다.

```powershell
python -m survey_harness make-template "C:\Users\GN\Desktop\축약형 가족관계척도 - 보건복지부 방문형 자료 (양식).pdf" --output templates\family-relationship-short-form.json --template-id family-relationship-short-form --name "축약형 가족관계 척도" --questions 15 --options 5
```

다중응답 문항이 있으면 `--multi`로 지정합니다.

```powershell
python -m survey_harness make-template ".\새양식.pdf" --output templates\new-form.json --template-id new-form --name "새 설문" --questions 20 --options 5 --multi 3,7-10
```

자동 생성된 템플릿은 `templates/*.json`에 저장됩니다. 같은 양식의 응답 PDF가 여러 페이지로 들어오면 이 템플릿이 모든 페이지에 반복 적용됩니다.

필요하면 `templates/family-relationship-short-form.json`의 `questions`를 실제 설문에 맞게 수정합니다.

템플릿 안에서 문항별 `response_type`은 아래처럼 저장됩니다.

- `single`: 하나만 선택하는 문항
- `multi`: 여러 개 선택 가능한 문항. 결과값은 `1;3;5`처럼 저장됩니다.

좌표는 비율 좌표입니다.

```json
[x1, y1, x2, y2]
```

예를 들어 `[0.120, 0.250, 0.145, 0.270]`은 페이지 너비의 12.0%-14.5%, 높이의 25.0%-27.0% 영역입니다.

새 설문 양식은 `templates/<양식명>.json`으로 추가합니다.

## 3. 단일 파일 인식

```powershell
python -m survey_harness run ".\샘플데이터.pdf" --template templates\family-relationship-short-form.json --output-dir outputs\sample_pdf_run --debug
```

결과:

- `*_recognized.csv`: 문항별 인식값
- `*_recognized.json`: 같은 결과의 JSON
- `*_summary.md`: 전체 문항 수와 애매한 문항 수 요약
- `*_debug.png`: 선택된 영역 표시 이미지
- `review/review_queue.md`: 채팅 검수용 애매한 문항 이미지 목록
- `review/crops/*.png`: 애매한 문항만 잘라낸 이미지
- `review/review_queue.csv`: 확정값을 기록할 검수 큐

## 4. 채팅 검수와 최종 결과 만들기

애매한 문항이 있으면 하네스가 `review/crops/*.png`로 해당 부분만 잘라냅니다. Codex가 이 이미지를 채팅에 5개씩 보여주고, 사용자가 답을 말하면 `review/review_queue.csv`의 `final_value`에 확정값을 기록합니다.

기본 규칙:

- `selected mark is too light`: 표시가 연하지만 위치가 분명하면 자동 인식값을 `final_value`에 미리 채웁니다.
- `top two options are too close`: 두 선택지가 비슷하게 잡힌 경우라 사람이 직접 판단합니다.
- `possible correction/cross-out`: X표, 취소선, 복수 표시처럼 응답자가 고친 흔적이 보이는 경우라 사람이 직접 판단합니다.
- 사용자가 `무응답`이라고 말하면 최종값도 `무응답`으로 기록합니다.

예:

```csv
review_id,source_file,page,question_id,recognized_value,confidence,notes,image_path,final_value
001,샘플데이터.pdf,6,Q03,1,0.0209,selected mark is too light,outputs/sample_pdf_run/review/crops/001_p6_Q03.png,1
```

검수가 끝나면 최종 결과 CSV를 만듭니다.

```powershell
python -m survey_harness finalize --recognized outputs\sample_pdf_run\샘플데이터_recognized.csv --review-decisions outputs\sample_pdf_run\review\review_queue.csv --output outputs\sample_pdf_run\샘플데이터_final.csv
```

## 5. 30장 테스트 정확도 평가

휴대폰 촬영 설문 30장을 `input/photos/`에 넣고, 정답 파일을 아래 형식으로 준비합니다.

```csv
source_file,page,question_id,expected_value
photo001.pdf,1,Q01,3
photo001.pdf,1,Q02,4
```

단일 이미지 파일은 `page`를 `1`로 둡니다. 여러 장이 들어 있는 응답 PDF는 PDF 안의 페이지 번호를 적습니다.

실행:

```powershell
python -m survey_harness evaluate --input-dir input\photos --template templates\family-relationship-short-form.json --answer-key input\answer_key.csv --output-dir outputs\evaluation --debug
```

결과:

- `outputs/evaluation/recognized_all.csv`
- `outputs/evaluation/accuracy_by_question.csv`
- `outputs/evaluation/summary.md`
- `outputs/evaluation/summary.json`

성공 기준은 템플릿의 `success_threshold` 값이며 기본값은 95%입니다.

## 설계 메모

이 하네스는 완성 앱이 아니라 정확도 검증 도구입니다. 모바일 앱, DB 업로드, 여러 양식 자동 판별은 제외하고, 양식별 템플릿을 등록해 같은 엔진으로 평가합니다.

## 다음 기능 후보

설문지 원본 양식에 메타정보 입력란을 추가하면, 응답값뿐 아니라 설문 맥락도 함께 읽는 흐름으로 확장할 수 있습니다.

추가할 입력란:

- 사전/사후 여부: 예를 들어 `사전`, `사후` 체크 또는 표기 영역
- 이름: 응답자 이름을 쓰는 영역

처리 흐름:

1. 양식 PDF에서 문항 영역과 별도로 메타정보 영역을 템플릿에 등록합니다.
2. 응답 PDF에서 사전/사후 여부와 이름 영역을 잘라냅니다.
3. 사전/사후 여부는 체크 위치 또는 텍스트로 자동 판독합니다.
4. 이름은 OCR 결과가 완벽하지 않을 수 있으므로 채팅 검수 큐에 올립니다.
5. Codex가 이름 crop 이미지를 보여주고, 사람이 확정한 이름을 최종 결과표에 반영합니다.

최종 결과표 예시:

```csv
page,phase,name,Q01,Q02,Q03,...
1,사전,홍길동,2,3,4,...
2,사후,홍길동,4,4,5,...
```

이름은 개인정보일 수 있으므로 공개 발표자료나 사례 정리에는 원문 이름을 넣지 않고, 필요하면 익명 ID로 바꿉니다.
