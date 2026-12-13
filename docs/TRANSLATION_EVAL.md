# 번역 평가 비교표 (PR #13)

자동 판정은 `must`(있어야 할 표현), `forbid`(나오면 안 되는 표현), 부정 표현, 반복만 봅니다. 자연스러움·의미는 **사람 평가** 열에 직접 0~2점으로 채워 주세요.
`전처리`는 모델에 실제로 들어간 영어(변경된 경우만)입니다. `dev`는 규칙을 만들 때 본 문장이라 낙관적이고, `validation`은 규칙 작성 뒤에 처음 돌린 문장입니다.

## 요약

| 세트 | 방식 | 문장 수 | 누락 | 오역 | 부정 손실 | 반복 | 평균 지연 | P95 |
|---|---|---|---|---|---|---|---|---|
| dev | 기존 | 28 | 0 | 4 | 0 | 0 | 0.37초 | 0.92초 |
| dev | 개선 | 28 | 0 | 2 | 0 | 0 | 0.38초 | 1.01초 |
| validation | 기존 | 41 | 7 | 2 | 0 | 1 | 0.56초 | 1.20초 |
| validation | 개선 | 41 | 4 | 0 | 0 | 0 | 0.56초 | 1.20초 |

## dev

| id | 원문 | 전처리 | 기존 | 개선 | 자동(기존/개선) | 사람 평가 |
|---|---|---|---|---|---|---|
| c1 | Two enemies at A main. |  | A 메인에서 두 명의 적 | A 메인에서 두 명의 적 | - / - | |
| c2 | Run it down. |  | 내려봐요 | 내려봐요 | - / - | |
| c3 | My ult's ready. | My ultimate ability's ready. | 내 자궁은 준비됐어 | 내 궁극기는 준비됐어 | - / - | |
| c4 | One shot, he's low. | One shot, he has little health left. | 한 번 발사하면 떨어질 거야 | 한 번 발사하면 체력이 떨어집니다. | - / - | |
| c5 | Rotate to B site. | Move to area B. | B 구역으로 이동해 | B 구역으로 이동해 | - / - | |
| c6 | The spike is down. | The bomb has been dropped. | 폭탄이 떨어졌어요 | 스파이크가 떨어졌습니다. | - / - | |
| c7 | Watch your back, he's flanking. |  | 뒤쪽을 돌봐요, 옆으로 가요 | 뒤쪽을 돌봐요, 옆으로 가요 | - / - | |
| c8 | Save this round. |  | 이 라운드를 절약해 | 이 라운드를 절약해 | - / - | |
| c9 | Push now! |  | 당장 밀라! | 당장 밀라! | - / - | |
| c10 | I need a heal. |  | 치료가 필요해 | 치료가 필요해 | - / - | |
| g1 | That's a walk. |  | 산책이야 | 산책이야 | 오역 / 오역 | |
| g2 | Blah blah. |  | 글래스 글래스 | 어쩌고저쩌고 | 오역 / - | |
| g3 | I'm going to play this. |  | 이걸 연주할게요. | 이걸 연주할게요. | 오역 / 오역 | |
| g4 | Thank you so much. |  | 정말 고마워요 | 정말 고마워요 | - / - | |
| g5 | I'll be right back. |  | 곧 돌아올게 | 곧 돌아올게 | - / - | |
| g6 | Can you hear me? |  | 내 말 들려? | 내 말 들려? | - / - | |
| g7 | Let's go get some food. |  | 좀 먹자 | 좀 먹자 | - / - | |
| g8 | That was a good game. |  | 좋은 경기였어 | 좋은 경기였어 | - / - | |
| p1 | Look at the site. |  | 현장을 보세요. | 현장을 보세요. | - / - | |
| p2 | He's a great peek-a-boo player. |  | 그는 훌륭한 뷰-아-부 선수입니다. | 그는 훌륭한 픽아부 플레이어입니다. | - / - | |
| p3 | I will rush to the station. |  | 난 경찰서로 달려갈 거야 | 난 경찰서로 달려갈 거야 | - / - | |
| p4 | The mid of the song is great. |  | 노래 중반은 훌륭합니다. | 노래 중반은 훌륭합니다. | - / - | |
| p5 | The spike in the graph looks strange. |  | 그래프의 폭탄은 이상해 보입니다. | 그래프의 톱니가 이상해 보입니다. | 오역 / - | |
| p6 | Can you save the file? |  | 파일을 저장할 수 있나요? | 파일을 저장할 수 있나요? | - / - | |
| l1 | I will watch the flank while you plant the spike, and then we can rotate to A site together. | I will watch the flank while you plant the bomb, and then we can move to area A together. | 당신이 폭탄을 설치하는 동안 나는 측면을 지켜보고, 그리고 우리는 함께 영역 A로 이동 할 수 있습니다. | 당신이 스파이크를 설치하는 동안 나는 측면을 지켜보고, 그리고 우리는 함께 영역 A로 이동 할 수 있습니다. | - / - | |
| l2 | Two enemies are at mid, one is low, so peek together and then fall back to the site if it goes wrong. | Two enemies are at the middle, one has little health left, so peek together and then fall back to the site if it goes wrong. | 두 명의 적이 중간에 있고, 한 명은 낮은 곳에 있습니다. 그래서 함께 살펴보고 잘못되면 다시 현장에 떨어집니다. | 두 명의 적들이 중간에 있고, 한 명은 체력이 거의 남아 있지 않아서 함께 살펴보고, 문제가 발생하면 현장에 다시 넘어갑니다. | - / - | |
| l3 | Okay, listen, I think we should save this round because we only have two rifles and the enemy team has full armor and all of their abilities. | Okay, listen, I think we should skip buying this round because we only have two rifles and the enemy team has full armor and all of their abilities. | 좋아, 들어봐, 난 우리가 이 라운드를 절약해야 한다고 생각합니다 왜냐하면 우리는 단지 두 개의 총을 가지고 있기 때문에 적 팀은 완전한 장갑과 모든 능력을 가지고 있기 때문입니다. | 좋아, 들어봐, 이 라운드를 사지 말아야 한다고 생각해요. 왜냐하면 우린 두 개의 총만 가지고 있고, 적의 팀은 전용 장갑과 모든 능력을 가지고 있기 때문이죠. | - / - | |
| l4 | I was going to tell you yesterday that the server was down again, but you were already offline, so I just went to sleep. |  | 어제 서버가 다시 다운됐다고 말씀드렸지만, 당신은 이미 오프라인이었기 때문에 잠자리에 들었어요. | 어제 서버가 다시 다운됐다고 말씀드렸지만, 당신은 이미 오프라인이었기 때문에 잠자리에 들었어요. | - / - | |

## validation

| id | 원문 | 전처리 | 기존 | 개선 | 자동(기존/개선) | 사람 평가 |
|---|---|---|---|---|---|---|
| v1 | Plant the spike at B site. | Plant the bomb at area B. | B 구역에 폭탄을 설치해 | B 구역에 스파이크를 설치해 | - / - | |
| v2 | Don't peek heaven, Jett is there. | Don't look at the upper floor, 제트 is there. | 윗층을 보지 마, 트가 거기 있어. | 윗층을 보지 마, 제트 저기 있어요. | 누락 / - | |
| v3 | Three enemies at C long. |  | C에서 3명의 적들이 있습니다. | C에서 3명의 적들이 있어. | - / - | |
| v4 | Don't rotate yet, wait for the ult. | Don't rotate yet, wait for the ultimate ability. | 아직 회전하지 말고 발작을 기다리세요. | 아직 회전하지 말고 궁극기를 기다리세요. | 누락 / - | |
| v5 | Defuse it, he is still alive! |  | 무력화시켜요, 아직 살아있어요! | 무력화시켜요, 아직 살아있어요! | 누락 / 누락 | |
| v6 | Save your gun, we are going to eco this round. | Keep your gun, we are going to eco this round. | 총을 들고 있어, 이 라운드엔 에코가 될거야. | 총을 들고 있어, 이 라운드엔 에코가 될거야. | - / - | |
| v7 | Our comms are bad, I can't hear you. |  | 통신이 안좋아, 못 들어요 | 통신이 안좋아, 못 들어요 | - / - | |
| v8 | One enemy is low on A short. |  | 한 명의 적은 A에서 낮습니다. | 한 명의 적은 A에서 낮습니다. | - / - | |
| v9 | He's low, one shot. | He has little health left, one shot. | 한 발도 떨어졌어 | 체력은 거의 없어, 한 발도 남았어 | 누락 / - | |
| v10 | Don't rush B, they have two on site. | Don't attack B quickly, they have two on site. | 빨리 B를 공격하지 마, 2명이 현장에서 있어요. | 빨리 B를 공격하지 마, 2명이 현장에서 있어요. | - / - | |
| v11 | Spike planted, hold your angles. | Bomb planted, hold your angles. | 폭탄이 투입됐습니다. 각을 잡으세요. | 스파이크가 투입됐습니다. 각을 잡으세요. | - / - | |
| v12 | Peek mid together with Reyna. | Look at the middle together with 레이나. | 레이나와 함께 중심을 보세요. | 레이나와 함께 중심을 보세요. | 누락 / 누락 | |
| v13 | Where is the spike carrier? | Where is the bomb carrier? | 폭탄 운반기가 어디 있어? | 스파이크 운반기가 어디 있어? | - / - | |
| v14 | Use your ult on A site now. | Use your ultimate ability on area A now. | 지금 A 영역에 자궁을 사용하세요. | 이제 영역 A에 궁극기를 사용해. | 오역 / - | |
| v15 | Nobody is on B site. | Nobody is on area B. | B 구역에 아무도 없어요 | B 구역에 아무도 없어요 | - / - | |
| v16 | Never peek mid alone. | Never look at the middle alone. | 중앙을 혼자 보지 마세요. | 중앙을 혼자 보지 마세요. | - / - | |
| v17 | We can't rotate to A, they have two there. |  | 우리는 A로 이동할 수 없습니다, 그들은 두 가지 있습니다. | 우리는 A로 회전할 수 없습니다, 그들은 두 가지 있습니다. | - / - | |
| v18 | Don't use your ult now. | Don't use your ultimate ability now. | 이제 자궁을 쓰지 마 | 지금 당신의 궁극기를 사용하지 마. | 오역 / - | |
| g1 | Please don't tell him about the surprise party. |  | 깜짝 파티에 대해 말하지 마세요. | 깜짝 파티에 대해 말하지 마세요. | - / - | |
| g2 | I can't believe it's already Friday. |  | 이미 금요일이라고 믿기지 않아요. | 이미 금요일이라고 믿기지 않아요. | - / - | |
| g3 | She has two dogs and three cats. |  | 그녀는 두 개의 개와 세 개의 고양이를 가지고 있습니다. | 그녀는 두 개의 개와 세 개의 고양이를 가지고 있습니다. | - / - | |
| g4 | Could you pass me the salt, please? |  | 소금을 보내 주시겠습니까? | 소금을 보내 주시겠습니까? | - / - | |
| g5 | We never go there on weekends. |  | 우리는 주말에는 결코 그곳에 가지 않습니다. | 우리는 주말에는 결코 그곳에 가지 않습니다. | - / - | |
| g6 | The spike in sales surprised everyone. |  | 매출의 폭파는 모든 사람들을 놀라게 했습니다. | 매출의 급증은 모두를 놀라게 했습니다. | - / - | |
| g7 | I need to peek at the cake in the oven. |  | 오븐에 있는 케이크를 보고 싶어요. | 오븐에 있는 케이크를 들여다볼 필요가 있어요. | - / - | |
| g8 | The site is down for maintenance. |  | 현장은 정비 중입니다. | 현장은 정비 중입니다. | 누락 / 누락 | |
| g9 | Let's save some money for the trip. |  | 여행을 위해 돈을 절약해 봅시다. | 여행을 위해 돈을 절약해 봅시다. | - / - | |
| g10 | My ultimate goal is to become a doctor. |  | 저의 궁극적인 목표는 의사가 되는 것입니다. | 저의 궁극적인 목표는 의사가 되는 것입니다. | - / - | |
| g11 | He didn't plant any trees last year. |  | 그는 작년에 나무를 심지 않았다. | 그는 작년에 나무를 심지 않았다. | - / - | |
| g12 | Don't rush me, I'm still deciding. |  | 서두르지 마, 아직 결정하고 있어요. | 서두르지 마, 아직 결정하고 있어요. | - / - | |
| p1 | The mid-season sale starts on Friday. |  | 시즌 중 판매는 금요일부터 시작됩니다. | 시즌 중 판매는 금요일부터 시작됩니다. | 누락 / 누락 | |
| p2 | Is this site safe for kids? |  | 이 사이트는 아이들에게 안전한가요? | 이 사이트는 아이들에게 안전한가요? | - / - | |
| p3 | We should rotate the tires every six months. |  | 6개월마다 타이어를 돌려야 합니다. | 6개월마다 타이어를 돌려야 합니다. | - / - | |
| p4 | That's a walk in the park. |  | 그건 공원에서 산책하는 것 같아요. | 그건 공원에서 산책하는 것 같아요. | - / - | |
| p5 | The enemy of my enemy is my friend. |  | 내 적의 적은 내 친구다. | 내 적의 적은 내 친구다. | - / - | |
| p6 | I'm low on money this month. |  | 이달엔 돈이 부족해 | 이달엔 돈이 부족해 | - / - | |
| r1 | Go go go go go go, push push push push, we need to rotate rotate rotate now! |  | 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 가 | 가 가 가 가 가 가 가 | 반복 / - | |
| r2 | And then he said that we should go to A and then he said that we should go to B and then he said that we should go back to A again. |  | 그리고 그는 우리가 A로 가야 한다고 말했습니다. 그리고 그는 우리가 B로 가야 한다고 말했습니다. 그리고 그는 우리가 다시 A로 가야 한다고 말했습니다. | 그리고 그는 우리가 A로 가야 한다고 말했습니다. 그리고 그는 우리가 B로 가야 한다고 말했습니다. 그리고 그는 우리가 다시 A로 가야 한다고 말했습니다. | - / - | |
| r3 | The enemy is at A, the enemy is at B, the enemy is at C, the enemy is at mid, the enemy is everywhere and we cannot hold any site. | The enemy is at A, the enemy is at B, the enemy is at C, the enemy is at the middle, the enemy is everywhere and we cannot hold any site. | 적은 A에 있고, 적은 B에 있고, 적은 C에 있고, 적은 중간에 있고, 적은 어디에나 있고, 우리는 어떤 지점을 지킬 수 없습니다. | 적은 A에 있고, 적은 B에 있고, 적은 C에 있고, 적은 중간에 있고, 적은 어디에나 있고, 우리는 어떤 지점을 지킬 수 없습니다. | - / - | |
| r4 | I think the problem is that we don't communicate and we don't use our abilities and we don't plan our rounds and we don't trust each other and we don't listen to each other. |  | 문제는 우리가 의사소통을 하지 않고, 우리의 능력을 사용하지 않고, 계획하지 않고, 서로를 신뢰하지 않고, 서로를 듣지 않는다는 것입니다. | 문제는 우리가 의사소통을 하지 않고, 우리의 능력을 사용하지 않고, 계획하지 않고, 서로를 신뢰하지 않고, 서로를 듣지 않는다는 것입니다. | - / - | |
| r5 | Okay so listen, two of them are at A main, one is at heaven, and the spike carrier is probably going to rush B with the other two, so don't leave the site until we hear the footsteps. | Okay so listen, two of them are at A main, one is at the upper floor, and the bomb carrier is probably going to rush B with the other two, so don't leave the site until we hear the footsteps. | 둘은 A 메인, 하나는 상층이고, 폭탄 운반기는 다른 둘과 함께 B에 달려갈 겁니다. 발자취가 들릴 때까지 현장을 떠나지 마세요. | 둘은 A 메인, 하나는 상층이고, 스파이크 운반기는 다른 둘과 함께 B에 달려갈 겁니다. 발자취가 들릴 때까지 현장을 떠나지 마세요. | - / - | |
