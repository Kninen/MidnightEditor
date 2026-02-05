// Sample TypeScript file for syntax highlight testing

interface Config {
  name: string;
  port: number;
  debug: boolean;
}

type Handler = (req: Request) => Response;

const config: Config = {
  name: "sample",
  port: 3000,
  debug: true,
};

function greet(name: string): string {
  return `Hello, ${name}!`;
}

class Greeter {
  private prefix: string;

  constructor(prefix: string = "Hi") {
    this.prefix = prefix;
  }

  say(who: string): void {
    console.log(`${this.prefix}, ${who}!`);
  }
}

export { greet, Greeter, Config };
