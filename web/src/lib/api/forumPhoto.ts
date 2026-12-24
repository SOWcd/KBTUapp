// A comment's photo on its way up, with its progress (fetch has none). Only the forum's writing fields import it: the start
// bundle doesn't carry it.
import { accountClosed, accountRequest } from '../state/recovery';
import { authHeaders } from './client';
import { ApiErr } from './errors';

export function uploadForumCommentPhoto(file: Blob, progress: (value: number) => void, signal: AbortSignal): Promise<{ id: string }> {
  if (accountClosed() || signal.aborted) return Promise.reject(new ApiErr('forbidden', 'init_data'));
  const account = accountRequest();
  return new Promise((resolve, reject) => {
    const req = new XMLHttpRequest();
    const cancel = () => req.abort();
    req.open('POST', '/api/forum-comment-photos');
    req.responseType = 'json';
    req.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
    for (const [name, value] of Object.entries(authHeaders())) req.setRequestHeader(name, value);
    req.upload.onprogress = (event) => { if (event.lengthComputable) progress(event.loaded / event.total); };
    req.onload = () => {
      if (req.status === 401) dispatchEvent(new Event('kb:web-session-ended'));
      if (req.status >= 200 && req.status < 300 && typeof req.response?.id === 'string') resolve(req.response);
      else reject(new ApiErr(req.response?.error || 'unavailable', req.response?.message));
    };
    req.onerror = req.onabort = () => reject(new ApiErr('unavailable'));
    req.onloadend = () => {
      signal.removeEventListener('abort', cancel);
      account.removeEventListener('abort', cancel);
    };
    signal.addEventListener('abort', cancel, { once: true });
    account.addEventListener('abort', cancel, { once: true });
    req.send(file);
  });
}
