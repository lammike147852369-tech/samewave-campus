import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, expect, it, vi} from 'vitest';
import CampusPage from '../app/page';
import {ApiError, CampusApi} from '../lib/api';
import {emailProblem, normalizeEmail} from '../lib/email';

it('converts full-width ＠ ． 。 and letters before checking', () => {
  expect(normalizeEmail('student＠nottingham。edu。my')).toBe('student@nottingham.edu.my');
  expect(normalizeEmail('ｓｔｕｄｅｎｔ＠ＮＯＴＴＩＮＧＨＡＭ．ｅｄｕ．ｍｙ')).toBe('student@nottingham.edu.my');
  expect(normalizeEmail('　student@nottingham｡edu｡my ')).toBe('student@nottingham.edu.my');
  expect(emailProblem('student@nottingham.edu.my', ['nottingham.edu.my'])).toBeNull();
  expect(emailProblem('student@gmail.com', ['nottingham.edu.my'])).toEqual({kind: 'domain', domains: ['nottingham.edu.my']});
  expect(emailProblem('student@nottingham.edu.my.evil.com', ['nottingham.edu.my'])?.kind).toBe('domain');
  expect(emailProblem('student', ['nottingham.edu.my'])).toEqual({kind: 'format'});
});

const request = vi.spyOn(CampusApi.prototype, 'request');
let serverRefuses = false;
beforeEach(() => {
  serverRefuses = false; request.mockReset();
  request.mockImplementation(async (path) => {
    if (path === '/config') return {development: false, mail_mode: 'azure', allowed_email_domains: ['nottingham.edu.my'], minimum_age: 18, verification_policy_configured: true, django_csrf: 'test'};
    if (path === '/me') throw new ApiError('请先登录', 401);
    if (path === '/auth/email-code') {if (serverRefuses) throw new ApiError('仅接受学校邮箱登录：@nottingham.edu.my。', 403); return {};}
    throw new Error('Unexpected API request: ' + path);
  });
});

it('sends the converted address and shows it in the box', async () => {
  const user = userEvent.setup(); render(<CampusPage/>);
  const box = await screen.findByLabelText('邮箱');
  await user.type(box, 'student＠nottingham。edu。my');
  await user.click(screen.getByRole('button', {name: '获取邮箱验证码'}));
  expect(request).toHaveBeenCalledWith('/auth/email-code', 'POST', {email: 'student@nottingham.edu.my'});
  expect(box).toHaveValue('student@nottingham.edu.my');
  expect(screen.queryByRole('alert')).toBeNull();
});

it('shows a wrong school domain next to the box without asking the server', async () => {
  const user = userEvent.setup(); render(<CampusPage/>);
  const box = await screen.findByLabelText('邮箱');
  await user.type(box, 'student@gmail.com');
  await user.click(screen.getByRole('button', {name: '获取邮箱验证码'}));
  const error = await screen.findByRole('alert');
  expect(error).toHaveTextContent('请使用学校邮箱：@nottingham.edu.my。');
  expect(error).toHaveAttribute('id', 'email-error');
  expect(box).toHaveAttribute('aria-invalid', 'true');
  expect(box).toHaveAttribute('aria-describedby', 'email-error');
  expect(request).not.toHaveBeenCalledWith('/auth/email-code', expect.anything(), expect.anything());
  await user.type(box, 'x');
  expect(screen.queryByRole('alert')).toBeNull();  // the message clears once the address is edited
});

it('shows the server refusing the address next to the box too', async () => {
  serverRefuses = true;
  const user = userEvent.setup(); render(<CampusPage/>);
  await user.type(await screen.findByLabelText('邮箱'), 'student@nottingham.edu.my');
  await user.click(screen.getByRole('button', {name: '获取邮箱验证码'}));
  expect(await screen.findByRole('alert')).toHaveTextContent('仅接受学校邮箱登录：@nottingham.edu.my。');
  expect(screen.getByRole('button', {name: '登录 / 创建账号 →'})).toBeDisabled();
});
