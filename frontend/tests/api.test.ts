import {afterEach, describe, expect, it, vi} from 'vitest';
import {ApiError, CampusApi, Config, splitInterests} from '../lib/api';
afterEach(()=>vi.unstubAllGlobals());
describe('student API client',()=>{
  it('sends both CSRF tokens with same-origin credentials, never in the URL',async()=>{
    const fetcher=vi.fn().mockResolvedValue({ok:true,json:async()=>({saved:true})});vi.stubGlobal('fetch',fetcher);
    const api=new CampusApi();api.setConfig({django_csrf:'django-test'} as Config);api.setSession('session-test');
    await api.request('/me/profile','PATCH',{version:1});
    expect(fetcher).toHaveBeenCalledWith('/api/v1/me/profile',expect.objectContaining({credentials:'same-origin',cache:'no-store',headers:expect.objectContaining({'X-CSRFToken':'django-test','X-Campus-CSRF':'session-test'}),body:'{"version":1}'}));
    api.clearSession();await api.request('/auth/logout','POST',{});
    expect(fetcher.mock.calls[1][1].headers['X-Campus-CSRF']).toBe('');
  });
  it('propagates conflict errors instead of reporting a successful save',async()=>{
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue({ok:false,status:409,json:async()=>({error:'资料版本冲突'})}));
    await expect(new CampusApi().request('/me/profile','PATCH',{})).rejects.toMatchObject({status:409,message:'资料版本冲突'});
  });
  it('uploads binary images without serializing them and handles bad server replies',async()=>{
    const fetcher=vi.fn().mockResolvedValue({ok:true,json:async()=>({})});vi.stubGlobal('fetch',fetcher);
    const blob=new Blob(['test'],{type:'image/png'});await new CampusApi().request('/media/id/complete','POST',blob);
    expect(fetcher.mock.calls[0][1]).toMatchObject({body:blob,headers:{'Content-Type':'image/png'}});
    fetcher.mockResolvedValueOnce({ok:false,status:503,json:async()=>{throw new Error();}});
    await expect(new CampusApi().request('/me')).rejects.toBeInstanceOf(ApiError);
  });
  it('keeps requests local and accepts niche interests',async()=>{
    await expect(new CampusApi().request('//evil.example')).rejects.toThrow('无效接口路径');
    expect(splitInterests('观鸟， 黑胶唱片\n桌游, ')).toEqual(['观鸟','黑胶唱片','桌游']);
  });
});
