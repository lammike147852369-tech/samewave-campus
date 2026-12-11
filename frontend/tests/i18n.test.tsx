import {render, screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach, expect, it, vi} from 'vitest';
import CampusPage from '../app/page';
import {I18nProvider, signLabel} from '../i18n';
import {zh} from '../i18n/zh';
import {en} from '../i18n/en';
import {ApiError, CampusApi, Me} from '../lib/api';

const me: Me = {user_information_exists: true, user: {id: 'test-user', email: 'student@example.test', campus: 'unm'}, profile: {nickname: '小林', age: 21, zodiac: '天秤座', zodiac_visible: true, interests: ['观鸟']}, private: {student_id: 'TEST1', whatsapp: '+60123456789', instagram: 'student_test'}, version: 1, visibility: 'draft', verification: {status: 'approved', expires: 4102444800}, media: [], csrf: 'session-test'};
let loggedIn = false, domains: string[] = [];
const request = vi.spyOn(CampusApi.prototype, 'request');
beforeEach(() => {
  loggedIn = false; domains = []; localStorage.clear(); request.mockReset();
  request.mockImplementation(async (path, method = 'GET') => {
    if (path === '/config') return {development: true, mail_mode: 'development', minimum_age: null, verification_policy_configured: false, allowed_email_domains: domains, django_csrf: 'test'};
    if (path === '/me' && method === 'GET') {if (!loggedIn) throw new ApiError('请先登录', 401); return me;}
    throw new Error('Unexpected API request: ' + path);
  });
});
const shape = (value: unknown): unknown => Array.isArray(value) ? value.length
  : typeof value === 'object' && value !== null ? Object.fromEntries(Object.entries(value).map(([k, v]) => [k, shape(v)])) : typeof value;

it('keeps the Chinese and English dictionaries in the same shape with no empty text', () => {
  expect(shape(en)).toEqual(shape(zh));
  const empties = (value: unknown, path = ''): string[] => typeof value === 'string' ? (value.trim() || path.endsWith('titleAfter') ? [] : [path])
    : typeof value === 'object' && value !== null ? Object.entries(value).flatMap(([k, v]) => empties(v, path + '.' + k)) : [];
  expect(empties(en)).toEqual([]);
});
it('switches the whole login screen to English and back, and remembers only the language', async () => {
  const user = userEvent.setup(); render(<I18nProvider><CampusPage/></I18nProvider>);
  expect(await screen.findByText('从你的校园邮箱开始')).toBeVisible();
  await user.click(screen.getByRole('button', {name: 'Switch to English'}));
  expect(screen.getByText('Start with your campus email')).toBeVisible();
  expect(screen.getByRole('button', {name: 'Log in / Create account →'})).toBeDisabled();
  expect(screen.queryByText('从你的校园邮箱开始')).not.toBeInTheDocument();
  expect(document.documentElement.lang).toBe('en');
  expect(Object.keys(localStorage)).toEqual(['samewave-lang']); expect(localStorage.getItem('samewave-lang')).toBe('en');
  await user.click(screen.getByRole('button', {name: '切换到中文'}));
  expect(screen.getByText('从你的校园邮箱开始')).toBeVisible();
});
it('opens in the saved language and shows the profile editor in English without changing stored values', async () => {
  loggedIn = true; localStorage.setItem('samewave-lang', 'en');
  render(<I18nProvider><CampusPage/></I18nProvider>);
  expect(await screen.findByLabelText('Nickname')).toHaveValue('小林');
  expect(screen.getByRole('button', {name: 'Save profile ✓'})).toBeVisible();
  const sign = screen.getByLabelText('Star sign (optional)') as HTMLSelectElement;
  expect(sign.value).toBe('天秤座'); expect(sign.selectedOptions[0]).toHaveTextContent('Libra');
  const preview = screen.getByText('Preview · only visible to you').closest('article');
  expect(preview).toHaveTextContent('Libra'); expect(preview).not.toHaveTextContent('TEST1');
  expect(signLabel('自定义', en)).toBe('自定义');
});
it('asks visitors to log in before opening any tab', async () => {
  const user = userEvent.setup(); render(<I18nProvider><CampusPage/></I18nProvider>);
  await screen.findByText('从你的校园邮箱开始');
  await user.click(screen.getByRole('button', {name: '校园广场'}));
  expect(screen.getByRole('status')).toHaveTextContent('请先登录');
  expect(screen.getByText('从你的校园邮箱开始')).toBeVisible();
});
it('tells visitors which school email is accepted only when the server has a domain rule', async () => {
  const user = userEvent.setup(); const first = render(<I18nProvider><CampusPage/></I18nProvider>);
  await screen.findByText('从你的校园邮箱开始');
  expect(screen.queryByText(/仅限学校邮箱/)).not.toBeInTheDocument();
  first.unmount(); domains = ['nottingham.edu.my'];
  render(<I18nProvider><CampusPage/></I18nProvider>);
  expect(await screen.findByText('仅限学校邮箱：@nottingham.edu.my')).toBeVisible();
  expect(screen.getByLabelText('邮箱')).toHaveAttribute('placeholder', 'you@nottingham.edu.my');
  await user.click(screen.getByRole('button', {name: 'Switch to English'}));
  expect(screen.getByText('School email only: @nottingham.edu.my')).toBeVisible();
});
