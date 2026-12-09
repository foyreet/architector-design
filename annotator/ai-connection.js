window.AIConnection = ({api, changed}) => {
  const services=[
    ['OpenAI','https://api.openai.com/v1'],['Anthropic','https://api.anthropic.com/v1'],
    ['Google Gemini','https://generativelanguage.googleapis.com/v1beta/openai'],['OpenRouter','https://openrouter.ai/api/v1'],
    ['DeepSeek','https://api.deepseek.com/v1'],['Groq','https://api.groq.com/openai/v1'],
    ['Ollama','http://localhost:11434/v1'],
  ];
  const el=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n;};
  const dialog=el('dialog');dialog.id='ai-setup';dialog.setAttribute('aria-labelledby','ai-setup-title');
  const heading=el('div');heading.className='dialog-heading';const title=el('h2',uiText('Подключить AI'));title.id='ai-setup-title';
  const close=el('button','×');close.setAttribute('aria-label',uiText('Закрыть настройку AI'));close.onclick=()=>dialog.close();heading.append(title,close);
  const note=el('p',uiText('Подключение действует для всех задач в Архитектор Дизайн. Материалы этапа передаются модели по вашему запросу.'));
  const provider=el('select');provider.id='ai-provider';provider.append(new Option(uiText('Другая модель · по адресу API'),'compatible'),new Option(uiText('Аккаунт ChatGPT · через Codex'),'codex'));
  const providerLabel=el('label',uiText('Способ подключения'));providerLabel.append(provider);
  const fields=el('div');
  function field(label,id,type='text'){const l=el('label',label),i=el('input');i.id=id;i.type=type;l.append(i);fields.append(l);return i;}
  const service=el('select');service.id='ai-service';service.append(new Option(uiText('Другой адрес'),''),...services.map(([name,url])=>new Option(name,url)));
  const serviceLabel=el('label',uiText('Сервис'));serviceLabel.append(service);fields.append(serviceLabel);
  const base=field(uiText('Адрес API (с /v1)'),'ai-base-url');base.placeholder='http://localhost:11434/v1';
  const model=field(uiText('Название модели'),'ai-model-name');
  const key=field(uiText('API-ключ, если требуется'),'ai-api-key','password');key.autocomplete='off';
  const hint=el('p');hint.className='muted';fields.append(hint);
  const codex=el('section');codex.id='ai-codex-guide';codex.setAttribute('aria-labelledby','ai-codex-title');
  const codexTitle=el('h3');codexTitle.id='ai-codex-title';const codexText=el('p');codexText.id='ai-codex-state';codexText.setAttribute('role','status');
  const install=el('div');install.id='ai-codex-install';const steps=el('ol');
  const step1=el('li');const instruction=el('p');const command=el('code');command.id='ai-codex-command';
  const copy=el('button',uiText('Скопировать команду'));copy.type='button';copy.id='ai-codex-copy';
  const help=el('a',uiText('Инструкция OpenAI по установке ↗'));help.href='https://learn.chatgpt.com/docs/codex/cli';help.target='_blank';help.rel='noopener noreferrer';
  step1.append(instruction,command,copy,help);
  steps.append(step1,el('li',uiText('После установки нажмите «Проверить снова».')),el('li',uiText('Когда Codex найден, нажмите «Войти через ChatGPT».')));
  const installedHint=el('p',uiText('Уже установили, но программа не найдена? Перезапустите Архитектор из нового окна терминала, в котором работает команда codex.'));installedHint.className='muted';
  install.append(steps,installedHint);
  const retry=el('button',uiText('Проверить снова'));retry.id='ai-codex-recheck';retry.type='button';
  codex.append(codexTitle,codexText,install,retry);
  const status=el('p');status.id='ai-setup-status';status.setAttribute('role','status');
  const actions=el('div');actions.className='project-actions';
  const save=el('button',uiText('Сохранить подключение'));save.className='primary';save.id='ai-save';
  const test=el('button',uiText('Сохранить и проверить API'));test.id='ai-test';
  let kept='',busy=false,checking=false,loading=false,capability=null,load=0;
  function describe(){
    const url=base.value.trim().replace(/\/+$/,''),cloud=url.startsWith('https://');
    service.value=services.some(s=>s[1]===url)?url:'';
    model.placeholder=cloud?uiText('Как в списке моделей сервиса'):uiText('Название установленной модели');
    hint.textContent=cloud?uiText('Нужен API-ключ из кабинета сервиса. Подписка ChatGPT или Claude его не заменяет.'):uiText('Для локальной модели ключ обычно не нужен.');
    // The server keeps the key only for the address it was saved with.
    key.placeholder=kept&&kept===url?uiText('Ключ сохранён локально'):'';
  }
  service.onchange=()=>{base.value=service.value;describe();(service.value?model:base).focus();};
  base.oninput=describe;
  function render(){
    const useCodex=provider.value==='codex';fields.hidden=useCodex;codex.hidden=!useCodex;test.hidden=useCodex;
    save.textContent=useCodex?uiText('Войти через ChatGPT'):uiText('Сохранить подключение');
    save.disabled=busy || loading || useCodex && (checking || !capability?.available);test.disabled=provider.disabled=busy||loading;retry.disabled=busy||checking;
    for(const input of [service,base,model,key])input.disabled=busy||loading;
    install.hidden=checking||!capability||capability.available;
    codexTitle.textContent=checking?uiText('Проверяем подключение…'):capability?.available?uiText('Можно войти через ChatGPT'):uiText('Подготовьте подключение ChatGPT');
    codexText.textContent=checking?uiText('Проверяем наличие программы Codex.'):capability?.available?uiText('Codex найден. Нажмите кнопку входа ниже и подтвердите вход на странице OpenAI. Доступ зависит от вашего аккаунта.'):capability?uiText('Архитектор пока не находит программу Codex. Она нужна, чтобы связать AI Chat с вашим аккаунтом ChatGPT.'):uiText('Не удалось проверить наличие Codex. Нажмите «Проверить снова».');
    if(capability){
      const windows=capability.platform==='win32';
      instruction.textContent=windows?uiText('Установите Codex по инструкции OpenAI для вашей системы.'):uiText('Откройте приложение «Терминал» и выполните команду установки Codex:');
      command.textContent=capability.npm_available?'npm install -g @openai/codex@latest':'curl -fsSL https://chatgpt.com/codex/install.sh | sh';
      command.hidden=copy.hidden=windows;installedHint.hidden=false;
    }
  }
  async function check(){
    checking=true;status.textContent='';render();
    try{capability=(await api('/api/codex/config',{})).codex;}
    catch(e){capability=null;status.textContent=uiText('Не удалось проверить подключение. ')+e.message;}
    finally{checking=false;render();}
  }
  retry.onclick=()=>check();
  copy.onclick=async()=>{try{await navigator.clipboard.writeText(command.textContent);status.textContent=uiText('Команда скопирована. Вставьте её в терминал и выполните.');}catch{status.textContent=uiText('Не удалось скопировать автоматически. Выделите команду и скопируйте её вручную.');}};
  provider.onchange=()=>{status.textContent='';render();};
  async function configure(checkAPI=false){
    if(busy||save.disabled)return;busy=true;render();status.textContent=checkAPI?uiText('Проверяем API…'):provider.value==='codex'?uiText('Открываем вход…'):uiText('Сохраняем…');
    try{
      const saved=await api('/api/codex/configure',{provider:provider.value,base_url:base.value,model:model.value,api_key:key.value,keep_key:!!kept});
      // Configuration is saved before a connection test: clear the key even when that test fails.
      if(provider.value==='compatible')base.value=saved.base_url;
      kept=provider.value==='compatible'&&saved.has_key===true?saved.base_url:'';key.value='';describe();
      if(provider.value==='codex'){const result=await api('/api/codex/login',{});if(!result.connected&&!result.login)throw new Error(uiText('Вход ещё не готов. Нажмите «Проверить снова».'));if(result.login){
        const link=el('a',uiText('Открыть страницу входа'));link.href=result.login.url;link.target='_blank';link.rel='noopener noreferrer';
        status.replaceChildren(link, document.createTextNode(uiText(' · Код: ')+result.login.code));
      }else{status.textContent=uiText('Аккаунт подключён.');}}
      else if(checkAPI){const result=await api('/api/codex/test',{});status.textContent=uiText('Модель ответила: «{0}». Можно использовать AI в задачах.',result.reply);}
      else{status.textContent=uiText('Подключение сохранено. Можно закрыть настройки.');}
      await changed();
    }catch(e){status.textContent=e.message;}
    finally{busy=false;render();status.scrollIntoView({block:'nearest'});}
  }
  save.onclick=()=>configure();test.onclick=()=>configure(true);
  actions.append(save,test);dialog.append(heading,note,providerLabel,fields,codex,actions,status);document.body.append(dialog);describe();render();
  return {open:async()=>{
    if(dialog.open)return;const request=++load;status.textContent='';capability=null;checking=loading=true;dialog.showModal();render();
    try{const c=await api('/api/codex/config',{});if(request!==load)return;provider.value=c.provider==='codex'?'codex':'compatible';base.value=c.base_url||'';model.value=c.model||'';key.value='';kept=c.has_key?c.base_url:'';describe();capability=c.codex;}
    catch(e){status.textContent=e.message;}
    finally{if(request===load){checking=loading=false;render();}}
  },isOpen:()=>dialog.open};
};
