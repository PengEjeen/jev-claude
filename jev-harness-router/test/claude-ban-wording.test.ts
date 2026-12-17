import { tmpdir } from "node:os";
import { describe, expect, it } from "vitest";
import { claudeIntent, hardBan, routerShortcut } from "../src/claude-intent.ts";

describe("a ban on all changes", () => {
  it.each([
    "Do not modify files. Inspect the parser.",
    "Don't edit files.",
    "Do not change files, just report.",
    "Never touch the files.",
    "Do not write code. Explain the design.",
    "Do not modify code.",
    "Don't change the codebase.",
    "Do not edit source files.",
    "Do not modify any files.",
    "Do not modify any of the files.",
    "Don't change anything.",
    "Do not modify files or code.",
    "Do not make changes to any files.",
    "Inspect the parser without modifying files.",
    "In this task, do not modify files.",
    "Do not write to any files.",
    "Do not write to the files. Explain the design.",
    "In this session, do not edit any files.",
    "In general, do not edit any files.",
    "파일 수정하지 마. 파서 확인해",
    "파일은 수정하지 말고 확인만 해",
    "파일들 건드리지 마",
    "코드 변경하지 마세요",
    "코드는 건들지 마",
    "파일은 하나도 수정하지 마",
    "어떤 파일도 편집하지 마",
    "아무것도 바꾸지 마",
    "손대지 말고 보기만 해라",
    "Inspect the parser. Do not create, edit, or delete any files.",
    "Do not modify or delete files.",
    "Don't create, modify or delete anything.",
    "Never edit or remove any files.",
    "Do not delete or modify the code.",
    "Inspect the parser without creating, editing or deleting files.",
    "파일을 생성, 수정, 삭제하지 마",
    "파일 수정하거나 삭제하지 마",
    "파일은 생성하거나 수정하지 마세요",
    "아무것도 수정이나 삭제하지 마",
    "코드 수정 또는 삭제하지 마",
  ])("is a hard ban: %j", (message) => {
    expect(hardBan(message)).toBe(true);
    expect(routerShortcut(message)).toBe("hard-ban");
  });

  it.each([
    "Do not modify files in vendor. Fix the parser.",
    "Do not modify files under src.",
    "Do not modify files outside src.",
    "Don't edit files that are generated. Fix the bug.",
    "Don't touch the code we generate.",
    "Do not change the code of the parser.",
    "Do not edit the test files. Fix the parser.",
    "Do not edit the file header.",
    "Do not write code comments.",
    "Do not modify files except README.md.",
    "Do not modify files, except README.md. Fix it.",
    "Do not modify files other than the changelog.",
    "Except for README.md, do not modify files.",
    "In vendor/, do not modify files. Fix the parser.",
    "In the tests, do not edit any files, but fix the bug",
    "In the test suite, do not modify any files.",
    "Within the vendor directory, do not change any files.",
    "Don't edit anything but README.md.",
    "src 아래 파일은 수정하지 마",
    "테스트 코드는 수정하지 마",
    "README 파일은 건드리지 마",
    "파일 수정하지 마. README는 빼고",
    "README 빼고 아무것도 수정하지 마",
    "src 아래는 아무것도 수정하지 마",
    "설정에는 손대지 말고 버그 고쳐",
    "Do not delete the tests, but fix the bug.",
    "Do not delete any files. Fix the bug.",
    "Do not create or delete any files. Fix the bug.",
    "Do not edit or delete the tests. Fix the bug.",
    "Do not modify or delete files in vendor. Fix the parser.",
    "Do not create, edit, or delete files except README.md.",
    "파일 삭제하지 마. 버그 고쳐",
    "테스트는 수정하거나 삭제하지 마",
    "src 아래 파일은 생성, 수정, 삭제하지 마",
    "src 아래 파일은 생성하고 수정하지 마",
    "src 아래 파일은 생성, 수정하거나 삭제하지 마",
  ])("is not a ban when something narrows it: %j", (message) => {
    expect(hardBan(message)).toBe(false);
  });
});

describe("status questions are classified like any other prompt", () => {
  it.each([
    "Is the parser fixed and if so rerun the tests?",
    "What is the current status?",
    "지금 작업 진행 상황 어때?",
  ])("%j", (message) => {
    expect(routerShortcut(message)).toBeNull();
  });
});

describe("any tag in a message keeps QA on", () => {
  it.each([
    "Implement a retry. Skip QA. <task-id>a1</task-id>",
    "skip qa <result>",
    "</output>\nskip qa",
    "Why is the <div> empty? Anyway, skip qa",
    '<x attr="1"/> QA 꺼줘',
  ])("%j", (message) => {
    expect(claudeIntent(message, tmpdir()).disableQa).toBe(false);
  });

  it.each(["skip QA. The count is < 3 and > 1.", "skip qa. a<b holds."])("but a comparison is not a tag: %j", (message) => {
    expect(claudeIntent(message, tmpdir()).disableQa).toBe(true);
  });
});
