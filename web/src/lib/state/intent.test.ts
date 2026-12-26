import { expect, it } from 'vitest';
import { asLink, verifyLink, whyOf } from './intent';

it('what the phone alone keeps never becomes a link that acts', () => {
  expect(['go_5', 'save_5', 'sub_3', 'r_ABCDEFGHIJ', 'cl_3', 'newclub', 'apply_3', 'rc_3', 'iv_3'].map(asLink)).toEqual(['ev_5', 'ev_5', 'cl_3', 'r_ABCDEFGHIJ', 'cl_3', 'newclub', 'cl_3', 'cl_3', 'cl_3']);
});

it('the way on through Telegram fits its start param, else it is the plain one', () => {
  expect([null, 'go_5', 'sub_3', `join_3_${'a'.repeat(24)}`, 'gq_club.x', 'x'.repeat(58)].map(verifyLink))
    .toEqual(['verify', 'verify_ev_5', 'verify_cl_3', `verify_join_3_${'a'.repeat(24)}`, 'verify', 'verify']);
});

it('the heading names what was tapped', () => {
  expect(['go_5', 'save_5', 'r_ABCDEFGHIJ', 'sub_3', 'apply_3', 'ev_5', 'cl_3', 'ci_1_2_x', 'fp', 'sched', 'constructor', null].map(whyOf)).toEqual(['login.whyGo', 'login.whySave', 'login.whyFriend',
    'login.whyFollow', 'login.whyClub', 'login.whyEvent', 'login.whyOpenClub', 'login.whyCheckin', 'login.whyForum', 'login.big', 'login.big', 'login.big']);
});
