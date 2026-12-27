// Cada plano es una función pura de t (segundos de la película): devuelve la escena de ese instante.
const { escena, camara, esfera, foco, sol, pantalla, mez, prog, suave, llama, LUNA, VELA } = await import(process.env.CINE_LIB);
const MESA = .755;                                            // altura de la tabla de la mesa

function taller(t, luz) {
  const s = escena('noche', { maxBounces: 5 });
  s.pon('suelo', {}, 'tierra'); s.pon('mesa');
  for (let i = 0; i < 15; i++) s.pon('tabla', { position: [-1.4 + i * .2, .95, -1.05 - (i % 3) * .012], rotation: [0, 0, (i % 4 - 1.5) * .5], scale: [1.25, 1.75, 1] });
  s.pon('farol', { position: [-.13, MESA, -.02], rotation: [0, 24, 0] });
  s.pon('libro', { position: [.17, MESA, -.14], rotation: [0, -28, 0] }); s.pon('libro', { position: [.16, MESA + .07, -.13], rotation: [0, 12, 0], scale: .86 });
  const l = [-.13, MESA + .13, -.02];
  esfera(s, l, .016, 150 * luz * llama(t));
  foco(s, [-1.6, 2.4, 1.8], [0, .8, 0], [.8, .8], 2.2, LUNA); foco(s, [1.6, 1.9, -.7], [.1, .85, 0], [.4, .6], 3.2, LUNA);
  s.extra = { luces: [{ p: l, a: .055 * luz, nucleo: 13, halo: 75, fuga: .04 }], polvo: { centro: [0, 1, 0], tam: [.9, .8, .9], base: .02, escala: .15 } };
  return s;
}

function farol(t) {
  const s = taller(t, suave(prog(t, 1.2, 3.6))), k = suave(prog(t, 0, 5.6)) * .5 + prog(t, 0, 5.6) * .5;
  camara(s, [mez(.42, .20, k), mez(1.14, 1.02, k), mez(1.55, 1.12, k)], [mez(.0, -.04, k), mez(1.0, .97, k), 0], 34, [-.13, .9, .05], .009);
  return s;
}

function app(t) {
  const s = taller(t, .8), k = suave(prog(t, 4.2, 10)) * .6 + prog(t, 4.2, 10) * .4, en = suave(prog(t, 4.6, 6.4));
  const d = { position: [.075, MESA, .20], rotation: [0, mez(-34, -8, k), 0] };
  s.pon('celular', d, 'vidrio'); pantalla(s, 'app.png', { ...d, brillo: en });
  camara(s, [mez(-.20, .06, k), mez(1.0, 1.02, k), mez(1.42, 1.24, k)], [.02, mez(.99, .985, k), .1], 34, [.075, .92, .20], .007);
  return s;
}
export const ESCENAS = { farol, app };
