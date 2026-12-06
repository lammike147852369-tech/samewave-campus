import type {Metadata, Viewport} from 'next';
import {I18nProvider} from '../i18n';
import '@fontsource-variable/fredoka';
import './globals.css';
export const metadata: Metadata = {title: '同频 Campus · 从共同爱好开始', description: '同频 Campus 注册与个人资料，发现共同兴趣，慢慢认识彼此。 SameWave Campus: meet classmates through shared interests.'};
export const viewport: Viewport = {width: 'device-width', initialScale: 1, themeColor: '#17123a'};
export default function RootLayout({children}: Readonly<{children: React.ReactNode}>) {
  return <html lang="zh-CN"><body><I18nProvider>{children}</I18nProvider></body></html>;
}
