import {hueOf, initialOf} from '../lib/avatar';

type Props = {id?: string; name?: string; photo?: string; size?: 'small' | 'big'; same?: boolean; alt?: string};
/** Round avatar: the approved photo when there is one, otherwise the first letter on a colour that is stable per person. */
export function Bubble({id, name, photo, size, same, alt = ''}: Props) {
  const classes = ['bubble', 'hue-' + hueOf(id || name || ''), size, same ? 'same' : ''].filter(Boolean).join(' ');
  return <span className={classes} aria-hidden={photo ? undefined : true}>
    {photo ? <img src={'/api/v1/media/' + photo} alt={alt}/> : initialOf(name)}
  </span>;
}
