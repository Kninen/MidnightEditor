function greet(n){return `Hello, ${n}!`;}
class Greeter{constructor(p="Hi"){this.prefix=p;}
say(who){console.log(`${this.prefix}, ${who}!`);}}
const g=new Greeter();
for(let i=0;i<3;i++){console.log(greet("World"));}
