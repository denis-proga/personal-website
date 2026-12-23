import {useTranslation} from 'react-i18next';
import './unreadBadge.css';

export default function UnreadBadge({count}){
  const {t}=useTranslation();
  if(!Number.isSafeInteger(count)||count<=0)return null;
  return <span className="dc-unread-count" aria-label={t('updates.unread',{count})}>{count>99?'99+':count}</span>;
}
