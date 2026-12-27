// 시안 공통 예시 데이터. 시각은 "지금"에서 몇 분 전인지로 적는다. 실제 서버가 줄 수 있는 정보만 쓴다.
window.MAP = {
  scenes: {
    busy: ['shop', 'jev', 'blog'],   // 바쁠 때: 이 프로젝트들이 일하는 중
    one: ['jev'],                    // 하나만
    idle: [],                        // 모두 쉬는 중
  },
  projects: [
    {id: 'shop', name: 'shop-app', task: '결제 오류 고치기', minutes: 18, gpt: 'linked',
      agents: [
        {id: 'lead', name: 'Claude', kind: 'delegate', target: null},
        {id: 'b1', name: '구현', parent: 'lead', kind: 'edit', target: 'Checkout.tsx'},
        {id: 'b2', name: '테스트', parent: 'lead', kind: 'run', target: 'cart.test.ts'},
      ],
      files: [{name: 'Checkout.tsx', kind: 'edit'}, {name: 'cart.ts', kind: 'edit'}, {name: 'cart.test.ts', kind: 'run'}],
      chat: [{who: 'me', text: '결제 버튼이 두 번 눌려요', ago: 21}, {who: 'gpt', text: '중복 요청을 막는 명세를 정리했어요.', ago: 19}],
      history: [{from: 170, to: 128, task: '장바구니 정리'}, {from: 96, to: 71, task: '쿠폰 적용'}, {from: 18, to: 0, task: '결제 오류 고치기'}]},
    {id: 'jev', name: 'jev-claude', task: '작업 지도 만들기', minutes: 6, gpt: 'waiting',
      agents: [{id: 'lead', name: 'Claude', kind: 'edit', target: 'map.html'}],
      files: [{name: 'map.html', kind: 'edit'}, {name: 'model.js', kind: 'read'}],
      chat: [{who: 'me', text: '지도 시안 보고 의견 줘', ago: 2}],
      history: [{from: 140, to: 104, task: '세션 정보 추출'}, {from: 60, to: 34, task: '화면 개편'}, {from: 6, to: 0, task: '작업 지도 만들기'}]},
    {id: 'blog', name: 'blog', task: '글 링크 검사', minutes: 3, gpt: 'none',
      agents: [{id: 'lead', name: 'Codex', kind: 'read', target: 'posts/'}],
      files: [{name: 'posts/', kind: 'read'}],
      chat: [],
      history: [{from: 88, to: 80, task: '오타 수정'}, {from: 3, to: 0, task: '글 링크 검사'}]},
    {id: 'docs', name: 'docs', task: '설치 안내 쓰기', minutes: 0, gpt: 'linked', agents: [], files: [], chat: [], history: [{from: 175, to: 150, task: '설치 안내 쓰기'}]},
  ],
  kinds: {edit: '수정', run: '실행', read: '읽기', delegate: '지휘'},
  gpt: {linked: '연결됨', waiting: '답변 기다림', none: '연결 안 됨'},
  alerts: ['자동화 꺼짐'],
};
