import { Fragment } from 'react';
import VideoAvatar from './VideoAvatar';

function EntryList({ layout, entries }) {
  if (layout === 'text' || layout === 'note') {
    return entries.map(({ id, description }) => (
      <p className={layout === 'note' ? 'cv-note' : undefined} key={id}>{description}</p>
    ));
  }

  if (layout === 'tags' || layout === 'list') {
    return (
      <ul className={layout === 'tags' ? 'cv-skills' : undefined}>
        {entries.map(({ id, title }) => <li key={id}>{title}</li>)}
      </ul>
    );
  }

  if (layout === 'levels') {
    return (
      <ul className="cv-languages">
        {entries.map(({ id, title, subtitle }) => (
          <li key={id}>
            <span>{title}</span>
            {subtitle && <span className="cv-languages__level">{subtitle}</span>}
          </li>
        ))}
      </ul>
    );
  }

  return entries.map(({ id, title, period, subtitle, description, bullets }) => (
    <div className="cv-entry" key={id}>
      {period && <p className="cv-entry__meta">{period}</p>}
      {title && <h3>{title}</h3>}
      {subtitle && <p>{subtitle}</p>}
      {description && <p className="cv-entry__desc">{description}</p>}
      {bullets.length > 0 && (
        <ul>{bullets.map((line, index) => <li key={index}>{line}</li>)}</ul>
      )}
    </div>
  ));
}

function SectionColumn({ sections }) {
  return (
    <div className="cv-col">
      {sections.map(({ id, heading, layout, entries }) => (
        <section key={id}>
          {heading && <h2>{heading}</h2>}
          <EntryList layout={layout} entries={entries} />
        </section>
      ))}
    </div>
  );
}

export default function ResumeDocument({ data }) {
  const { name, role, location, phone, email, hasPhoto, sections } = data;
  const left = sections.filter(({ column }) => column === 'left');
  const right = sections.filter(({ column }) => column === 'right');
  const contact = [
    { key: 'location', value: location },
    { key: 'phone', value: phone },
    { key: 'email', value: email, href: `mailto:${email}` },
  ].filter(({ value }) => value);

  return (
    <>
      {(name || role || hasPhoto || contact.length > 0) && (
        <div className="cv-header-row">
          {hasPhoto && <VideoAvatar alt={name} />}
          <div className="cv-header-info">
            {name && <h1>{name}</h1>}
            {role && <p className="cv-role">{role}</p>}
            {contact.length > 0 && (
              <p className="cv-contact">
                {contact.map(({ key, value, href }, index) => (
                  <Fragment key={key}>
                    {index > 0 && ' · '}
                    {href ? <a href={href}>{value}</a> : value}
                  </Fragment>
                ))}
              </p>
            )}
          </div>
        </div>
      )}

      {sections.length > 0 && (
        <div className={left.length && right.length ? 'cv-columns' : 'cv-columns cv-columns--single'}>
          {left.length > 0 && <SectionColumn sections={left} />}
          {right.length > 0 && <SectionColumn sections={right} />}
        </div>
      )}
    </>
  );
}
