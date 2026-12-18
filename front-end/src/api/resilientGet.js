import apiClient from './client';
import { retryRead } from './retryRead.mjs';

export default function resilientGet(url, config = {}, validate = data => data) {
  const { signal, timeout, ...rest } = config;
  return retryRead(
    options => apiClient.get(url, { ...rest, ...options }).then(({ data }) => validate(data)),
    { signal, timeout },
  );
}
