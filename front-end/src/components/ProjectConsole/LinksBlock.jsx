import './Links.css';

// Две кнопки: GitHub и Live. Выезжают с боков навстречу друг другу, по краю
// каждой пробегает световая полоса, а у Live ещё пульсирует зелёная точка
// «онлайн». Анимация короткая: пользователь пришёл сюда за ссылкой.
const STEP = 140;

// Сколько длится вся анимация блока, мс
export const linksDuration = () => 1100;

export default function LinksBlock({ project }) {
  return (
    <div className="pl">
      {project.github_url && (
        <a
          href={project.github_url}
          target="_blank"
          rel="noreferrer noopener"
          className="pl-link pl-link--from-left"
          style={{ '--i': 0, '--step': `${STEP}ms` }}
        >
          GitHub ↗
        </a>
      )}
      {project.live_url && (
        <a
          href={project.live_url}
          target="_blank"
          rel="noreferrer noopener"
          className="pl-link pl-link--primary pl-link--from-right"
          style={{ '--i': project.github_url ? 1 : 0, '--step': `${STEP}ms` }}
        >
          <i className="pl-dot" aria-hidden="true" />
          Live ↗
        </a>
      )}
    </div>
  );
}
